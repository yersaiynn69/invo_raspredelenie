# -*- coding: utf-8 -*-
"""Гео-утилиты для маршрутизации InvoTaxi по г. Атырау."""

from __future__ import annotations

import math
from functools import lru_cache
from typing import TYPE_CHECKING

from core.anchors_data import NORTH_BANK_ANCHORS, SOUTH_BANK_ANCHORS

if TYPE_CHECKING:
    from config import RouterConfig

R_EARTH_KM = 6371.0

_active_config: "RouterConfig | None" = None


def set_geo_config(config: "RouterConfig") -> None:
    global _active_config
    _active_config = config
    _bank_of_rounded.cache_clear()
    _road_distance_km_rounded.cache_clear()


def _cfg() -> "RouterConfig":
    if _active_config is None:
        from config import DEFAULT_CONFIG
        return DEFAULT_CONFIG
    return _active_config


def haversine_km(lat1, lon1, lat2, lon2):
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R_EARTH_KM * math.atan2(math.sqrt(a), math.sqrt(1 - a))


@lru_cache(maxsize=4096)
def _bank_of_rounded(lat_r, lon_r):
    d_south = min(haversine_km(lat_r, lon_r, alat, alon) for alat, alon in SOUTH_BANK_ANCHORS)
    d_north = min(haversine_km(lat_r, lon_r, alat, alon) for alat, alon in NORTH_BANK_ANCHORS)
    return "south" if d_south < d_north else "north"


def bank_of(lat, lon):
    return _bank_of_rounded(round(lat, 5), round(lon, 5))


def same_bank(lat1, lon1, lat2, lon2):
    return bank_of(lat1, lon1) == bank_of(lat2, lon2)


def crosses_river(lat1, lon1, lat2, lon2):
    return not same_bank(lat1, lon1, lat2, lon2)


@lru_cache(maxsize=200_000)
def _road_distance_km_rounded(lat1, lon1, lat2, lon2, winding_key: float, bridge_key: str):
    cfg = _cfg()
    if _bank_of_rounded(lat1, lon1) == _bank_of_rounded(lat2, lon2):
        return haversine_km(lat1, lon1, lat2, lon2) * winding_key

    best = None
    for blat, blon in cfg.bridges:
        leg1 = haversine_km(lat1, lon1, blat, blon)
        leg2 = haversine_km(blat, blon, lat2, lon2)
        total = (leg1 + leg2) * winding_key
        if best is None or total < best:
            best = total
    return best


def road_distance_km(lat1, lon1, lat2, lon2):
    cfg = _cfg()
    bridge_key = f"{cfg.old_bridge_lat},{cfg.old_bridge_lon}|{cfg.new_bridge_lat},{cfg.new_bridge_lon}"
    return _road_distance_km_rounded(
        round(lat1, 5), round(lon1, 5), round(lat2, 5), round(lon2, 5),
        cfg.road_winding_factor, bridge_key,
    )


def road_time_minutes(lat1, lon1, lat2, lon2, speed_kmh=None):
    cfg = _cfg()
    speed = speed_kmh if speed_kmh is not None else cfg.avg_speed_kmh
    dist = road_distance_km(lat1, lon1, lat2, lon2)
    return (dist / speed) * 60.0


def in_bbox(lat, lon, config=None) -> bool:
    cfg = config or _cfg()
    return (
        cfg.bbox_lat_min <= lat <= cfg.bbox_lat_max
        and cfg.bbox_lon_min <= lon <= cfg.bbox_lon_max
    )
