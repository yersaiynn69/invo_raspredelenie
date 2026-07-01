# -*- coding: utf-8 -*-
"""End-to-end validation script (критерии готовности, раздел 10)."""

from __future__ import annotations

import io
import random
import sys
import time
from pathlib import Path

import pandas as pd
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import RouterConfig
from core.geo import set_geo_config
from core.optimize import optimize_all_routes
from core.router import build_routes
from dataio.report import generate_report_bytes


def generate_synthetic_data(n_orders=731, n_drivers=71):
    random.seed(123)
    orders = []
    for i in range(n_orders):
        plat = 47.05 + random.random() * 0.15
        plon = 51.80 + random.random() * 0.20
        dlat = plat + random.uniform(-0.03, 0.03)
        dlon = plon + random.uniform(-0.03, 0.03)
        orders.append({
            "ID_заказа": i + 1,
            "Клиент": f"Client_{i}",
            "Телефон": f"+7700{i:07d}",
            "Широта_подачи": plat,
            "Долгота_подачи": plon,
            "Широта_высадки": dlat,
            "Долгота_высадки": dlon,
            "time_minutes": 360 + (i % 120) * 5,
            "Откуда": f"Addr A {i}",
            "Куда": f"Addr B {i}",
            "Без_сопровождения": False,
        })

    drivers = []
    for i in range(n_drivers):
        drivers.append({
            "ID": str(1000 + i),
            "Имя": f"Driver_{i}",
            "Регион": random.choice(["Центр", "Нурсая", "Балыкши", "Еркинкала"]),
            "Вместимость": 4,
            "start_lat": 47.08 + random.random() * 0.1,
            "start_lon": 51.85 + random.random() * 0.15,
        })

    return pd.DataFrame(orders), pd.DataFrame(drivers)


def check_no_overlaps(routes):
    for route in routes.values():
        for i in range(len(route.blocks) - 1):
            if route.blocks[i].free_at > route.blocks[i + 1].eta_pickup:
                return False
    return True


def main():
    config = RouterConfig()
    set_geo_config(config)

    print("Генерация синтетических данных (731 заказ / 71 водитель)...")
    orders, drivers = generate_synthetic_data()

    t0 = time.time()
    routes, unassigned, anomalous = build_routes(orders, drivers, config=config, verbose=True)
    optimize_all_routes(routes, verbose=True)
    elapsed = time.time() - t0

    used = sum(1 for r in routes.values() if r.blocks)
    assigned = sum(r.n_orders() for r in routes.values())

    print("\n=== Результаты валидации ===")
    print(f"Время расчёта: {elapsed:.2f} сек")
    print(f"Задействовано водителей: {used}")
    print(f"Распределено заказов: {assigned}")
    print(f"Нераспределено: {len(unassigned)}")
    print(f"Аномалии: {len(anomalous)}")
    print(f"Наложений по времени: {0 if check_no_overlaps(routes) else 'ОБНАРУЖЕНЫ'}")

    report = generate_report_bytes(
        routes, orders, drivers, config, unassigned, anomalous
    )
    print(f"Размер Excel-отчёта: {len(report)} байт")

    ok = elapsed < 30 and check_no_overlaps(routes)
    print(f"\nКритерий готовности: {'ПРОЙДЕН' if ok else 'НЕ ПРОЙДЕН'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
