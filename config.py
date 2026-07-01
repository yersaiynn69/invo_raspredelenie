# -*- coding: utf-8 -*-
"""Настраиваемые параметры маршрутизации InvoTaxi."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import List, Tuple


@dataclass
class RouterConfig:
    service_time_min: int = 12
    time_window_slack: int = 15
    radii_km: List[float] = field(default_factory=lambda: [2, 5, 10, 999])
    idle_gap_threshold_min: int = 45
    max_sane_city_distance_km: float = 60.0
    day_start_min: int = 6 * 60
    use_all_drivers: bool = False  # False = минимально достаточное число

    old_bridge_lat: float = 47.0985
    old_bridge_lon: float = 51.9070
    new_bridge_lat: float = 47.0820
    new_bridge_lon: float = 51.9230
    road_winding_factor: float = 1.35
    avg_speed_kmh: float = 28.0

    bbox_lat_min: float = 46.85
    bbox_lat_max: float = 47.35
    bbox_lon_min: float = 51.55
    bbox_lon_max: float = 52.15

    @property
    def bridges(self) -> List[Tuple[float, float]]:
        return [
            (self.old_bridge_lat, self.old_bridge_lon),
            (self.new_bridge_lat, self.new_bridge_lon),
        ]

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "RouterConfig":
        known = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in known}
        return cls(**filtered)


DEFAULT_CONFIG = RouterConfig()
