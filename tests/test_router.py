# -*- coding: utf-8 -*-

import pandas as pd
import pytest

from config import RouterConfig
from core.geo import set_geo_config
from core.router import build_routes


@pytest.fixture
def config():
    cfg = RouterConfig()
    set_geo_config(cfg)
    return cfg


def _sample_orders(n=5):
    base_time = 8 * 60
    rows = []
    for i in range(n):
        rows.append({
            "ID_заказа": f"T{i}",
            "Клиент": f"Client {i}",
            "Телефон": f"+7700{i:07d}",
            "Широта_подачи": 47.100 + i * 0.001,
            "Долгота_подачи": 51.900 + i * 0.001,
            "Широта_высадки": 47.102 + i * 0.001,
            "Долгота_высадки": 51.905 + i * 0.001,
            "time_minutes": base_time + i * 30,
            "Откуда": "A",
            "Куда": "B",
            "Без_сопровождения": False,
        })
    return pd.DataFrame(rows)


def _sample_drivers(n=3):
    rows = []
    for i in range(n):
        rows.append({
            "ID": str(100 + i),
            "Имя": f"Driver {i}",
            "Регион": "Центр",
            "Вместимость": 4,
            "start_lat": 47.100,
            "start_lon": 51.900,
        })
    return pd.DataFrame(rows)


def test_no_time_overlaps(config):
    orders = _sample_orders(8)
    drivers = _sample_drivers(3)
    routes, unassigned, _ = build_routes(orders, drivers, config=config, verbose=False)

    for route in routes.values():
        blocks = route.blocks
        for i in range(len(blocks) - 1):
            assert blocks[i].free_at <= blocks[i + 1].eta_pickup


def test_time_windows_respected(config):
    orders = _sample_orders(5)
    drivers = _sample_drivers(2)
    routes, _, _ = build_routes(orders, drivers, config=config, verbose=False)

    slack = config.time_window_slack
    for route in routes.values():
        for b in route.blocks:
            assert b.target_time - slack <= b.eta_pickup <= b.target_time + slack


def test_anomalous_order_excluded(config):
    orders = _sample_orders(2)
    orders.loc[0, "Широта_высадки"] = 50.0
    orders.loc[0, "Долгота_высадки"] = 50.0
    drivers = _sample_drivers(2)
    _, _, anomalous = build_routes(orders, drivers, config=config, verbose=False)
    assert 0 in anomalous


def _generate_dataset(n_orders=50, n_drivers=10):
    import random
    random.seed(42)
    orders = []
    for i in range(n_orders):
        plat = 47.08 + random.random() * 0.08
        plon = 51.85 + random.random() * 0.12
        orders.append({
            "ID_заказа": i,
            "Клиент": f"C{i}",
            "Широта_подачи": plat,
            "Долгота_подачи": plon,
            "Широта_высадки": plat + random.uniform(-0.02, 0.02),
            "Долгота_высадки": plon + random.uniform(-0.02, 0.02),
            "time_minutes": 420 + i * 8,
        })
    orders_df = pd.DataFrame(orders)

    drivers = []
    for i in range(n_drivers):
        drivers.append({
            "ID": str(i),
            "Имя": f"D{i}",
            "Вместимость": 4,
            "start_lat": 47.10,
            "start_lon": 51.90,
        })
    return orders_df, pd.DataFrame(drivers)


def test_performance_under_30_sec(config):
    orders, drivers = _generate_dataset(100, 15)
    import time
    t0 = time.time()
    routes, unassigned, _ = build_routes(orders, drivers, config=config, verbose=False)
    elapsed = time.time() - t0
    assert elapsed < 30
    assigned = sum(r.n_orders() for r in routes.values())
    assert assigned + len(unassigned) <= len(orders)


def test_no_overlaps_large_dataset(config):
    orders, drivers = _generate_dataset(80, 12)
    routes, _, _ = build_routes(orders, drivers, config=config, verbose=False)
    for route in routes.values():
        for i in range(len(route.blocks) - 1):
            assert route.blocks[i].free_at <= route.blocks[i + 1].eta_pickup
