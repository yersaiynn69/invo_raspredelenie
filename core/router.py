# -*- coding: utf-8 -*-
"""Построение маршрутов методом cheapest insertion."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd

from core.geo import road_distance_km, road_time_minutes

if TYPE_CHECKING:
    from config import RouterConfig


class TripBlock:
    __slots__ = [
        "order_idx", "p_lat", "p_lon", "d_lat", "d_lon", "target_time",
        "eta_pickup", "eta_dropoff", "free_at",
    ]

    def __init__(self, order_idx, p_lat, p_lon, d_lat, d_lon, target_time):
        self.order_idx = order_idx
        self.p_lat, self.p_lon = p_lat, p_lon
        self.d_lat, self.d_lon = d_lat, d_lon
        self.target_time = target_time
        self.eta_pickup = None
        self.eta_dropoff = None
        self.free_at = None

    def clone(self):
        c = TripBlock(self.order_idx, self.p_lat, self.p_lon, self.d_lat, self.d_lon, self.target_time)
        c.eta_pickup, c.eta_dropoff, c.free_at = self.eta_pickup, self.eta_dropoff, self.free_at
        return c


class DriverRoute:
    def __init__(self, driver_id, name, start_lat, start_lon, capacity, config, start_time_min=None):
        self.driver_id = driver_id
        self.name = name
        self.start_lat = start_lat
        self.start_lon = start_lon
        self.capacity = capacity
        self.config = config
        self.start_time_min = start_time_min if start_time_min is not None else config.day_start_min
        self.blocks = []

    def n_orders(self):
        return len(self.blocks)

    def total_route_time_min(self):
        if not self.blocks:
            return 0.0
        return self.blocks[-1].free_at - self.start_time_min

    def total_distance_km(self):
        if not self.blocks:
            return 0.0
        dist = road_distance_km(self.start_lat, self.start_lon, self.blocks[0].p_lat, self.blocks[0].p_lon)
        dist += road_distance_km(
            self.blocks[0].p_lat, self.blocks[0].p_lon,
            self.blocks[0].d_lat, self.blocks[0].d_lon,
        )
        for i in range(len(self.blocks) - 1):
            dist += road_distance_km(
                self.blocks[i].d_lat, self.blocks[i].d_lon,
                self.blocks[i + 1].p_lat, self.blocks[i + 1].p_lon,
            )
            dist += road_distance_km(
                self.blocks[i + 1].p_lat, self.blocks[i + 1].p_lon,
                self.blocks[i + 1].d_lat, self.blocks[i + 1].d_lon,
            )
        return dist

    def _recompute_from(self, blocks, start_idx, start_time, start_lat, start_lon):
        cfg = self.config
        cur_time = start_time
        cur_lat, cur_lon = start_lat, start_lon
        max_idle = 0.0

        for i in range(start_idx, len(blocks)):
            b = blocks[i]
            travel_to_pickup = road_time_minutes(cur_lat, cur_lon, b.p_lat, b.p_lon)
            raw_eta = cur_time + travel_to_pickup

            lo = b.target_time - cfg.time_window_slack
            hi = b.target_time + cfg.time_window_slack
            actual_pickup = max(raw_eta, lo)
            if actual_pickup > hi:
                return False, None
            idle = max(0.0, actual_pickup - raw_eta)
            max_idle = max(max_idle, idle)

            b.eta_pickup = actual_pickup
            after_pickup_service = actual_pickup + cfg.service_time_min
            travel_to_drop = road_time_minutes(b.p_lat, b.p_lon, b.d_lat, b.d_lon)
            b.eta_dropoff = after_pickup_service + travel_to_drop
            b.free_at = b.eta_dropoff + cfg.service_time_min

            cur_time = b.free_at
            cur_lat, cur_lon = b.d_lat, b.d_lon

        return True, max_idle

    def try_insert(self, order_idx, p_lat, p_lon, target_time, d_lat, d_lon):
        n = len(self.blocks)

        if n == 0:
            candidate_positions = [0]
        else:
            time_diffs = [(abs(self.blocks[i].target_time - target_time), i) for i in range(n)]
            time_diffs.sort()
            anchor = time_diffs[0][1]
            window = 4
            lo = max(0, anchor - window)
            hi = min(n, anchor + window + 1)
            positions = set(range(lo, hi + 1))
            positions.add(0)
            positions.add(n)
            candidate_positions = sorted(positions)

        old_total = self.total_route_time_min()
        best = None

        for pos in candidate_positions:
            trial = [b.clone() for b in self.blocks]
            new_block = TripBlock(order_idx, p_lat, p_lon, d_lat, d_lon, target_time)
            trial.insert(pos, new_block)

            if pos == 0:
                seg_start_time = self.start_time_min
                seg_start_lat, seg_start_lon = self.start_lat, self.start_lon
            else:
                prev = trial[pos - 1]
                seg_start_time = prev.free_at
                seg_start_lat, seg_start_lon = prev.d_lat, prev.d_lon

            ok, max_idle = self._recompute_from(trial, pos, seg_start_time, seg_start_lat, seg_start_lon)
            if not ok:
                continue

            new_total = trial[-1].free_at - self.start_time_min
            extra_time = new_total - old_total

            if best is None or extra_time < best["extra_time_min"]:
                best = {
                    "ok": True,
                    "new_blocks": trial,
                    "extra_time_min": extra_time,
                    "idle_gap_min": max_idle,
                }

        if best is None:
            return {"ok": False}
        return best

    def commit_insert(self, insert_result):
        self.blocks = insert_result["new_blocks"]

    def nearest_point_to(self, lat, lon):
        best = road_distance_km(self.start_lat, self.start_lon, lat, lon)
        for b in self.blocks:
            d1 = road_distance_km(b.p_lat, b.p_lon, lat, lon)
            d2 = road_distance_km(b.d_lat, b.d_lon, lat, lon)
            best = min(best, d1, d2)
        return best


def _flag_anomalous_orders(orders_df, config):
    anomalous = []
    keep_mask = []
    for idx, row in orders_df.iterrows():
        d = road_distance_km(
            row["Широта_подачи"], row["Долгота_подачи"],
            row["Широта_высадки"], row["Долгота_высадки"],
        )
        if d > config.max_sane_city_distance_km:
            anomalous.append(idx)
            keep_mask.append(False)
        else:
            keep_mask.append(True)
    clean_df = orders_df[keep_mask].copy()
    return clean_df, anomalous


def build_routes(orders_df, drivers_df, config=None, verbose=True):
    from config import DEFAULT_CONFIG
    from core.geo import set_geo_config

    if config is None:
        config = DEFAULT_CONFIG
    set_geo_config(config)

    clean_df, anomalous = _flag_anomalous_orders(orders_df, config)
    orders_sorted = clean_df.sort_values("time_minutes")

    driver_routes = {}
    for _, d in drivers_df.iterrows():
        driver_routes[d["ID"]] = DriverRoute(
            driver_id=d["ID"],
            name=d["Имя"],
            start_lat=d["start_lat"],
            start_lon=d["start_lon"],
            capacity=d["Вместимость"],
            config=config,
        )

    active_driver_ids = []
    unassigned = []

    for oidx, row in orders_sorted.iterrows():
        plat, plon = row["Широта_подачи"], row["Долгота_подачи"]
        dlat, dlon = row["Широта_высадки"], row["Долгота_высадки"]
        ttime = row["time_minutes"]

        chosen_driver, chosen_result = None, None

        for radius in config.radii_km:
            in_radius = []
            for did in active_driver_ids:
                route = driver_routes[did]
                d_km = route.nearest_point_to(plat, plon)
                if d_km <= radius:
                    in_radius.append((did, d_km))
            in_radius.sort(key=lambda x: x[1])

            best_did, best_res = None, None
            for did, _ in in_radius:
                res = driver_routes[did].try_insert(oidx, plat, plon, ttime, dlat, dlon)
                if not res["ok"]:
                    continue
                if res["idle_gap_min"] > config.idle_gap_threshold_min:
                    continue
                if best_res is None or res["extra_time_min"] < best_res["extra_time_min"]:
                    best_did, best_res = did, res

            if best_did is not None:
                chosen_driver, chosen_result = best_did, best_res
                break

        if chosen_driver is None:
            inactive = [d for d in driver_routes if d not in active_driver_ids]
            inactive_sorted = sorted(
                inactive,
                key=lambda did: road_distance_km(
                    driver_routes[did].start_lat, driver_routes[did].start_lon, plat, plon
                ),
            )
            for did in inactive_sorted[:10]:
                res = driver_routes[did].try_insert(oidx, plat, plon, ttime, dlat, dlon)
                if res["ok"]:
                    chosen_driver, chosen_result = did, res
                    active_driver_ids.append(did)
                    break

        if chosen_driver is None:
            best_did, best_res = None, None
            for did in active_driver_ids:
                res = driver_routes[did].try_insert(oidx, plat, plon, ttime, dlat, dlon)
                if res["ok"] and (best_res is None or res["extra_time_min"] < best_res["extra_time_min"]):
                    best_did, best_res = did, res
            if best_did is not None:
                chosen_driver, chosen_result = best_did, best_res

        if chosen_driver is None:
            unassigned.append(oidx)
            continue

        if chosen_driver not in active_driver_ids:
            active_driver_ids.append(chosen_driver)
        driver_routes[chosen_driver].commit_insert(chosen_result)

    if verbose:
        used = sum(1 for r in driver_routes.values() if r.blocks)
        print(f"Задействовано водителей: {used} из {len(driver_routes)}")
        print(f"Распределено заказов: {len(orders_sorted) - len(unassigned)} из {len(orders_df)}")
        print(f"Нераспределено: {len(unassigned)}")
        print(f"Аномальные координаты (исключены): {len(anomalous)}")

    return driver_routes, unassigned, anomalous
