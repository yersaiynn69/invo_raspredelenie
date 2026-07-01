# -*- coding: utf-8 -*-
"""Генератор выходного Excel-отчёта."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Any, Dict, List, Optional

import pandas as pd

from config import RouterConfig
from core.router import DriverRoute
from dataio.clean_fields import clean_address, clean_name, clean_phone, get_order_field


def _min_to_hhmm(minutes: float) -> str:
    m = int(round(minutes))
    return f"{m // 60:02d}:{m % 60:02d}"


def _build_methodology_sheet(config: RouterConfig, stats: dict) -> pd.DataFrame:
    lines = [
        ("Дата формирования", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("SERVICE_TIME_MIN", config.service_time_min),
        ("TIME_WINDOW_SLACK", config.time_window_slack),
        ("RADII_KM", str(config.radii_km)),
        ("IDLE_GAP_THRESHOLD_MIN", config.idle_gap_threshold_min),
        ("ROAD_WINDING_FACTOR", config.road_winding_factor),
        ("AVG_SPEED_KMH", config.avg_speed_kmh),
        ("MAX_SANE_CITY_DISTANCE_KM", config.max_sane_city_distance_km),
        ("Старый мост", f"{config.old_bridge_lat}, {config.old_bridge_lon}"),
        ("Новый мост", f"{config.new_bridge_lat}, {config.new_bridge_lon}"),
        ("Bounding box lat", f"{config.bbox_lat_min} – {config.bbox_lat_max}"),
        ("Bounding box lon", f"{config.bbox_lon_min} – {config.bbox_lon_max}"),
        ("Всего заказов", stats.get("total_orders", 0)),
        ("Распределено", stats.get("assigned_orders", 0)),
        ("Нераспределено", stats.get("unassigned_count", 0)),
        ("Задействовано водителей", stats.get("used_drivers", 0)),
        ("Аномалии координат (исключены)", stats.get("anomalous_count", 0)),
        ("Исправлено координат вручную", stats.get("manual_fixes", 0)),
    ]
    return pd.DataFrame(lines, columns=["Параметр", "Значение"])


def _build_driver_summary(
    driver_routes: Dict[Any, DriverRoute],
    drivers_df: pd.DataFrame,
) -> pd.DataFrame:
    rows = []
    driver_info = {str(r["ID"]): r for _, r in drivers_df.iterrows()}

    for did, route in driver_routes.items():
        info = driver_info.get(str(did), {})
        if route.blocks:
            start_min = route.start_time_min
            end_min = route.blocks[-1].free_at
            status = "задействован"
        else:
            start_min = end_min = None
            status = "свободен"

        rows.append({
            "ID": did,
            "Имя": route.name,
            "Регион": info.get("Регион", ""),
            "Модель": info.get("Модель", ""),
            "Гос. номер": info.get("Гос_номер", ""),
            "Заказов": route.n_orders(),
            "Начало смены": _min_to_hhmm(start_min) if start_min is not None else "",
            "Конец смены": _min_to_hhmm(end_min) if end_min is not None else "",
            "Длительность (ч)": round((end_min - start_min) / 60, 2) if start_min is not None and end_min is not None else 0,
            "Пробег (км)": round(route.total_distance_km(), 1),
            "Статус": status,
        })

    return pd.DataFrame(rows)


def _build_detail_sheet(
    driver_routes: Dict[Any, DriverRoute],
    orders_df: pd.DataFrame,
) -> pd.DataFrame:
    rows = []
    order_lookup = orders_df.set_index(orders_df.index)

    for did, route in driver_routes.items():
        if not route.blocks:
            continue
        for trip_num, block in enumerate(route.blocks, 1):
            oidx = block.order_idx
            if oidx in order_lookup.index:
                order = order_lookup.loc[oidx]
            else:
                order = {}

            rows.append({
                "Водитель": route.name,
                "ID водителя": did,
                "№ поездки": trip_num,
                "ID заказа": get_order_field(order, "ID_заказа", default=str(oidx)),
                "Клиент": clean_name(get_order_field(order, "Клиент", "Ф.И.О. Инвалида")),
                "Телефон": clean_phone(get_order_field(order, "Телефон", "номер тел.")),
                "Плановое время": _min_to_hhmm(block.target_time),
                "Расчётная подача": _min_to_hhmm(block.eta_pickup),
                "Расчётная высадка": _min_to_hhmm(block.eta_dropoff),
                "Откуда": clean_address(get_order_field(order, "Откуда")),
                "Куда": clean_address(get_order_field(order, "Куда")),
                "Без сопровождения": get_order_field(order, "Без_сопровождения", default=""),
            })

    return pd.DataFrame(rows)


def _build_exceptions_sheet(
    orders_df: pd.DataFrame,
    unassigned: List,
    anomalous: List,
    geo_anomalies: List[dict],
    manual_fixes: List[dict],
) -> pd.DataFrame:
    rows = []

    for oidx in unassigned:
        if oidx in orders_df.index:
            o = orders_df.loc[oidx]
            rows.append({
                "Тип": "нераспределён",
                "ID заказа": get_order_field(o, "ID_заказа", default=str(oidx)),
                "Клиент": clean_name(get_order_field(o, "Клиент", "Ф.И.О. Инвалида")),
                "Телефон": clean_phone(get_order_field(o, "Телефон", "номер тел.")),
                "Причина": "не найден водитель в допустимом временном окне",
                "Откуда": clean_address(get_order_field(o, "Откуда")),
                "Куда": clean_address(get_order_field(o, "Куда")),
            })

    for oidx in anomalous:
        if oidx in orders_df.index:
            o = orders_df.loc[oidx]
            rows.append({
                "Тип": "аномалия расстояния",
                "ID заказа": get_order_field(o, "ID_заказа", default=str(oidx)),
                "Клиент": clean_name(get_order_field(o, "Клиент", "Ф.И.О. Инвалида")),
                "Телефон": clean_phone(get_order_field(o, "Телефон", "номер тел.")),
                "Причина": "расстояние подача→высадка превышает порог",
                "Откуда": clean_address(get_order_field(o, "Откуда")),
                "Куда": clean_address(get_order_field(o, "Куда")),
            })

    for fix in manual_fixes:
        rows.append({
            "Тип": "исправление координат",
            "ID заказа": fix.get("entity_id", ""),
            "Клиент": fix.get("label", ""),
            "Причина": f"{fix.get('entity_type')} / {fix.get('field')} вне bounding box",
            "Исходное значение": f"({fix.get('orig_lat', '')}, {fix.get('orig_lon', '')})",
            "Применённое значение": f"({fix.get('lat', '')}, {fix.get('lon', '')})",
        })

    for a in geo_anomalies:
        if not any(r.get("entity_id") == a.get("entity_id") for r in manual_fixes):
            rows.append({
                "Тип": "координата вне города",
                "ID заказа": a.get("entity_id", ""),
                "Клиент": a.get("label", ""),
                "Причина": f"{a.get('entity_type')} / {a.get('field')}",
                "Исходное значение": f"({a.get('lat')}, {a.get('lon')})",
                "Применённое значение": "требует проверки",
            })

    return pd.DataFrame(rows) if rows else pd.DataFrame(columns=[
        "Тип", "ID заказа", "Клиент", "Телефон", "Причина", "Откуда", "Куда"
    ])


def generate_report_bytes(
    driver_routes: Dict[Any, DriverRoute],
    orders_df: pd.DataFrame,
    drivers_df: pd.DataFrame,
    config: RouterConfig,
    unassigned: List,
    anomalous: List,
    geo_anomalies: Optional[List[dict]] = None,
    manual_fixes: Optional[List[dict]] = None,
) -> bytes:
    geo_anomalies = geo_anomalies or []
    manual_fixes = manual_fixes or []

    assigned = sum(r.n_orders() for r in driver_routes.values())
    used = sum(1 for r in driver_routes.values() if r.blocks)

    stats = {
        "total_orders": len(orders_df),
        "assigned_orders": assigned,
        "unassigned_count": len(unassigned),
        "used_drivers": used,
        "anomalous_count": len(anomalous),
        "manual_fixes": len(manual_fixes),
    }

    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        _build_methodology_sheet(config, stats).to_excel(writer, sheet_name="Методология", index=False)
        _build_driver_summary(driver_routes, drivers_df).to_excel(writer, sheet_name="Сводка по водителям", index=False)
        _build_detail_sheet(driver_routes, orders_df).to_excel(writer, sheet_name="Детальный маршрут", index=False)
        _build_exceptions_sheet(orders_df, unassigned, anomalous, geo_anomalies, manual_fixes).to_excel(
            writer, sheet_name="Исключения и допущения", index=False
        )

    buf.seek(0)
    return buf.getvalue()
