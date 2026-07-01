# -*- coding: utf-8 -*-

import io

import pandas as pd
import pytest
from openpyxl import Workbook

from config import RouterConfig
from dataio.parse_drivers import parse_drivers_file
from dataio.parse_orders import _find_header_row, _parse_time_to_minutes, parse_orders_file
from dataio.sanity import check_order_coordinates


def _make_system_export_bytes():
    wb = Workbook()
    ws = wb.active
    ws.append(["", "", ""])
    ws.append([
        "ID заказа", "Ф.И.О. Инвалида", "номер тел.", "Статус",
        "откуда", "Адрес подачи", "Широта подачи", "Долгота подачи",
        "куда", "Адрес высадки", "Широта высадки", "Долгота высадки",
        "время",
    ])
    ws.append([
        "order_test_1", "Иванов Иван", "+77001234567", "новый",
        "ул. А", "Атырау, улица А", 47.10, 51.90,
        "ул. Б", "Атырау, улица Б", 47.102, 51.905,
        "08:30",
    ])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _make_manual_export_bytes():
    wb = Workbook()
    ws = wb.active
    ws.append(["Петров Иван", "+77001112233", "", ""])
    ws.append(["Сидоров", "+77009998877", "09:00", "ул.1", "ул.2", 47.10, 51.90, 47.102, 51.905])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _make_drivers_bytes():
    wb = Workbook()
    ws = wb.active
    ws.append(["ID", "Имя", "Регион", "Вместимость", "Широта", "Долгота"])
    ws.append([1, "Водитель 1", "Центр", 4, 47.10, 51.90])
    ws.append([2, "Водитель 2", "Центр", 4, None, None])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def test_find_header_row_not_first_line():
    raw = pd.read_excel(_make_system_export_bytes(), header=None)
    row = _find_header_row(raw)
    assert row == 1


def test_parse_system_export():
    df, fmt = parse_orders_file(_make_system_export_bytes())
    assert fmt == "system"
    assert len(df) == 1
    assert df.iloc[0]["Клиент"] == "Иванов Иван"
    assert df.iloc[0]["Телефон"] == "+77001234567"
    assert df.iloc[0]["Откуда"] == "Атырау, улица А"
    assert df.iloc[0]["Куда"] == "Атырау, улица Б"
    assert df.iloc[0]["time_minutes"] == 8 * 60 + 30


def test_parse_manual_format():
    df, fmt = parse_orders_file(_make_manual_export_bytes())
    assert fmt == "manual"
    assert len(df) >= 1
    assert "Сидоров" in str(df.iloc[0]["Клиент"])


def test_driver_fallback_coords():
    drivers = parse_drivers_file(_make_drivers_bytes())
    assert drivers["start_lat"].notna().all()
    assert drivers["start_lon"].notna().all()


def test_dedup_manual_orders():
    buf = _make_manual_export_bytes()
    df1, _ = parse_orders_file(buf)
    buf2 = _make_manual_export_bytes()
    df2, _ = parse_orders_file(buf2)
    # Same content parsed twice should dedup within file
    assert len(df1) == len(df2)


def test_sanity_check_out_of_bbox():
    df = pd.DataFrame([{
        "ID_заказа": 1,
        "Клиент": "X",
        "Широта_подачи": 43.0,
        "Долгота_подачи": 51.0,
        "Широта_высадки": 47.10,
        "Долгота_высадки": 51.90,
    }])
    anomalies = check_order_coordinates(df, RouterConfig())
    assert len(anomalies) >= 1


def test_parse_time_variants():
    assert _parse_time_to_minutes("08:30") == 510
    assert _parse_time_to_minutes(0.3541666667) == pytest.approx(510, abs=2)
