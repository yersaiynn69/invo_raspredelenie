# -*- coding: utf-8 -*-

import copy

import pandas as pd
import pytest

from config import RouterConfig
from core.geo import set_geo_config
from core.optimize import optimize_route_2opt
from core.router import DriverRoute, TripBlock, build_routes


@pytest.fixture
def config():
    cfg = RouterConfig()
    set_geo_config(cfg)
    return cfg


def _make_route_with_blocks(config):
    route = DriverRoute("1", "Test", 47.100, 51.900, 4, config)
    blocks = []
    for i, t in enumerate([480, 540, 600]):
        b = TripBlock(i, 47.10 + i * 0.002, 51.90, 47.102 + i * 0.002, 51.905, t)
        blocks.append(b)
    route.blocks = blocks
    from core.optimize import _validate_and_time
    _validate_and_time(blocks, route.start_time_min, route.start_lat, route.start_lon, config)
    return route


def test_rejected_swap_does_not_mutate_route(config):
    route = _make_route_with_blocks(config)
    original_free_at = [b.free_at for b in route.blocks]
    original_order = [b.order_idx for b in route.blocks]

    blocks_snapshot = copy.deepcopy(original_order)
    optimize_route_2opt(route, max_iterations=5)

    # Even if swaps accepted, blocks should remain valid
    for b in route.blocks:
        assert b.free_at is not None

    # Specifically: if no improvement, order unchanged
    if [b.order_idx for b in route.blocks] == blocks_snapshot:
        assert [b.free_at for b in route.blocks] == original_free_at


def test_deep_clone_isolation(config):
    route = _make_route_with_blocks(config)
    orig_eta = route.blocks[0].eta_pickup

    trial = [b.clone() for b in route.blocks]
    trial[0], trial[1] = trial[1], trial[0]
    from core.optimize import _validate_and_time
    _validate_and_time(trial, route.start_time_min, route.start_lat, route.start_lon, config)

    assert route.blocks[0].eta_pickup == orig_eta


def test_build_and_optimize_pipeline(config):
    rows = []
    for i in range(6):
        rows.append({
            "ID_заказа": f"O{i}",
            "Широта_подачи": 47.10 + i * 0.001,
            "Долгота_подачи": 51.90,
            "Широта_высадки": 47.102 + i * 0.001,
            "Долгота_высадки": 51.905,
            "time_minutes": 480 + i * 25,
            "Клиент": f"C{i}",
        })
    orders = pd.DataFrame(rows)
    drivers = pd.DataFrame([
        {"ID": "1", "Имя": "D1", "Вместимость": 4, "start_lat": 47.10, "start_lon": 51.90},
        {"ID": "2", "Имя": "D2", "Вместимость": 4, "start_lat": 47.10, "start_lon": 51.90},
    ])
    routes, _, _ = build_routes(orders, drivers, config=config, verbose=False)
    from core.optimize import optimize_all_routes
    optimize_all_routes(routes, verbose=False)
    assigned = sum(r.n_orders() for r in routes.values())
    assert assigned > 0
