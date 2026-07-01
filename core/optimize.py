# -*- coding: utf-8 -*-
"""Локальная 2-opt оптимизация маршрутов."""

from __future__ import annotations

from core.geo import road_time_minutes


def _validate_and_time(blocks, start_time, start_lat, start_lon, config):
    cur_time = start_time
    cur_lat, cur_lon = start_lat, start_lon

    for b in blocks:
        travel_to_pickup = road_time_minutes(cur_lat, cur_lon, b.p_lat, b.p_lon)
        raw_eta = cur_time + travel_to_pickup
        lo = b.target_time - config.time_window_slack
        hi = b.target_time + config.time_window_slack
        actual_pickup = max(raw_eta, lo)
        if actual_pickup > hi:
            return False, None

        after_pickup_service = actual_pickup + config.service_time_min
        travel_to_drop = road_time_minutes(b.p_lat, b.p_lon, b.d_lat, b.d_lon)
        eta_dropoff = after_pickup_service + travel_to_drop
        free_at = eta_dropoff + config.service_time_min

        b.eta_pickup = actual_pickup
        b.eta_dropoff = eta_dropoff
        b.free_at = free_at

        cur_time = free_at
        cur_lat, cur_lon = b.d_lat, b.d_lon

    return True, cur_time - start_time


def _deep_clone_blocks(blocks):
    return [b.clone() for b in blocks]


def optimize_route_2opt(route, max_iterations=200):
    config = route.config
    n = len(route.blocks)
    if n < 3:
        return 0

    improvements = 0
    ok0, cur_total = _validate_and_time(
        route.blocks, route.start_time_min, route.start_lat, route.start_lon, config
    )
    if not ok0:
        return 0

    for _ in range(max_iterations):
        best_swap = None
        best_total = cur_total

        for i in range(n):
            for j in range(i + 1, n):
                trial = _deep_clone_blocks(route.blocks)
                trial[i], trial[j] = trial[j], trial[i]

                ok, total = _validate_and_time(
                    trial, route.start_time_min, route.start_lat, route.start_lon, config
                )
                if ok and total < best_total - 1e-6:
                    best_total = total
                    best_swap = (i, j)

        if best_swap is None:
            break

        i, j = best_swap
        route.blocks[i], route.blocks[j] = route.blocks[j], route.blocks[i]
        ok_final, total_final = _validate_and_time(
            route.blocks, route.start_time_min, route.start_lat, route.start_lon, config
        )
        assert ok_final
        cur_total = total_final
        improvements += 1

    return improvements


def optimize_all_routes(driver_routes, verbose=True):
    total_improvements = 0
    total_before = sum(r.total_route_time_min() for r in driver_routes.values() if r.blocks)

    for route in driver_routes.values():
        if not route.blocks:
            continue
        total_improvements += optimize_route_2opt(route)

    total_after = sum(r.total_route_time_min() for r in driver_routes.values() if r.blocks)

    if verbose:
        print(f"2-opt: {total_improvements} перестановок принято")
        print(
            f"Суммарное время маршрутов: {total_before:.0f} -> {total_after:.0f} мин "
            f"(экономия {total_before - total_after:.0f} мин)"
        )

    return driver_routes
