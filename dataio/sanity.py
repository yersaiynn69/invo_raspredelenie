# -*- coding: utf-8 -*-
"""Санити-чек координат относительно bounding box Атырау."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import List, Optional

import pandas as pd

from config import RouterConfig
from core.geo import in_bbox


@dataclass
class GeoAnomaly:
    entity_type: str  # 'order' | 'driver'
    entity_id: str
    field: str  # 'pickup' | 'dropoff' | 'driver'
    lat: float
    lon: float
    label: str = ""

    def to_dict(self):
        return asdict(self)


def check_order_coordinates(orders_df: pd.DataFrame, config: RouterConfig) -> List[GeoAnomaly]:
    anomalies = []
    for idx, row in orders_df.iterrows():
        oid = str(row.get("ID_заказа", idx))
        client = str(row.get("Клиент", ""))
        label = f"{oid} {client}".strip()

        for field, lat_col, lon_col in [
            ("pickup", "Широта_подачи", "Долгота_подачи"),
            ("dropoff", "Широта_высадки", "Долгота_высадки"),
        ]:
            lat, lon = row.get(lat_col), row.get(lon_col)
            if pd.isna(lat) or pd.isna(lon):
                continue
            if not in_bbox(float(lat), float(lon), config):
                anomalies.append(GeoAnomaly(
                    entity_type="order",
                    entity_id=str(idx),
                    field=field,
                    lat=float(lat),
                    lon=float(lon),
                    label=label,
                ))
    return anomalies


def check_driver_coordinates(drivers_df: pd.DataFrame, config: RouterConfig) -> List[GeoAnomaly]:
    anomalies = []
    for _, row in drivers_df.iterrows():
        lat, lon = row.get("Широта"), row.get("Долгота")
        if pd.isna(lat) or pd.isna(lon):
            continue
        if not in_bbox(float(lat), float(lon), config):
            anomalies.append(GeoAnomaly(
                entity_type="driver",
                entity_id=str(row.get("ID", "")),
                field="driver",
                lat=float(lat),
                lon=float(lon),
                label=str(row.get("Имя", "")),
            ))
    return anomalies


def apply_coordinate_fixes(
    orders_df: pd.DataFrame,
    drivers_df: pd.DataFrame,
    fixes: List[dict],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Применить ручные исправления координат из UI."""
    orders = orders_df.copy()
    drivers = drivers_df.copy()

    lat_col_map = {
        ("order", "pickup"): ("Широта_подачи", "Долгота_подачи"),
        ("order", "dropoff"): ("Широта_высадки", "Долгота_высадки"),
        ("driver", "driver"): ("Широта", "Долгота"),
    }

    for fix in fixes:
        key = (fix["entity_type"], fix["field"])
        if key not in lat_col_map:
            continue
        lat_col, lon_col = lat_col_map[key]
        eid = fix["entity_id"]

        if fix["entity_type"] == "order":
            mask = orders.index.astype(str) == str(eid)
            if mask.any():
                orders.loc[mask, lat_col] = float(fix["lat"])
                orders.loc[mask, lon_col] = float(fix["lon"])
        elif fix["entity_type"] == "driver":
            mask = drivers["ID"].astype(str) == str(eid)
            if mask.any():
                drivers.loc[mask, lat_col] = float(fix["lat"])
                drivers.loc[mask, lon_col] = float(fix["lon"])
                drivers.loc[mask, "start_lat"] = float(fix["lat"])
                drivers.loc[mask, "start_lon"] = float(fix["lon"])

    return orders, drivers
