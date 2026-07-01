# -*- coding: utf-8 -*-

import pytest

from config import RouterConfig
from core.geo import bank_of, road_distance_km, set_geo_config, same_bank


@pytest.fixture
def config():
    cfg = RouterConfig()
    set_geo_config(cfg)
    return cfg


def test_bank_of_known_regions(config):
    assert bank_of(47.076, 51.885) == "south"
    assert bank_of(47.104, 51.907) == "north"


def test_road_distance_same_bank_shorter_than_cross_river(config):
    d_same = road_distance_km(47.100, 51.890, 47.104, 51.907)
    d_cross = road_distance_km(47.100, 51.890, 47.076, 51.885)
    assert d_cross > d_same


def test_road_distance_cache_consistent(config):
    a = road_distance_km(47.100, 51.890, 47.104, 51.907)
    b = road_distance_km(47.100, 51.890, 47.104, 51.907)
    assert a == b


def test_same_bank_consistency(config):
    lat1, lon1 = 47.076, 51.885
    lat2, lon2 = 47.078, 51.870
    assert same_bank(lat1, lon1, lat2, lon2)
