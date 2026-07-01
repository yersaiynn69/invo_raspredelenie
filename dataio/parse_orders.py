# -*- coding: utf-8 -*-
"""Парсер файлов заказов (системная выгрузка и ручное распределение)."""

from __future__ import annotations

import re
from datetime import datetime, time
from typing import List, Optional, Tuple

import pandas as pd

from dataio.clean_fields import clean_address, clean_name, clean_phone, pick_address

ORDER_HEADER_KEYWORDS = [
    "id заказа", "статус", "широта подачи", "долгота подачи",
    "клиент", "телефон", "время", "откуда", "куда", "ф.и.о",
]

MANUAL_ORDER_COLS = [
    "assigned_driver", "Клиент", "Телефон", "Время", "Откуда", "Куда",
    "Широта_подачи", "Долгота_подачи", "Широта_высадки", "Долгота_высадки",
    "Без_сопровождения", "time_minutes", "ID_заказа",
]


def _normalize(text) -> str:
    if pd.isna(text):
        return ""
    return re.sub(r"\s+", " ", str(text).strip().lower())


def _parse_time_to_minutes(val) -> Optional[int]:
    if pd.isna(val):
        return None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if val < 1:
            return int(round(val * 24 * 60))
        return int(val)
    if isinstance(val, time):
        return val.hour * 60 + val.minute
    if isinstance(val, datetime):
        return val.hour * 60 + val.minute
    s = str(val).strip()
    for fmt in ("%H:%M:%S", "%H:%M", "%H.%M"):
        try:
            t = datetime.strptime(s, fmt)
            return t.hour * 60 + t.minute
        except ValueError:
            continue
    return None


def _find_header_row(raw: pd.DataFrame, max_scan: int = 25) -> Optional[int]:
    best_row, best_score = None, 0
    for i in range(min(max_scan, len(raw))):
        row_vals = [_normalize(v) for v in raw.iloc[i].tolist()]
        score = sum(1 for kw in ORDER_HEADER_KEYWORDS if any(kw in v for v in row_vals))
        if score > best_score:
            best_score = score
            best_row = i
    return best_row if best_score >= 2 else None


def _looks_like_phone(text: str) -> bool:
    digits = re.sub(r"\D", "", text)
    return len(digits) >= 10


def _looks_like_driver_header(row_vals: List[str]) -> bool:
    non_empty = [v for v in row_vals if v]
    if len(non_empty) < 1:
        return False
    joined = " ".join(non_empty)
    if _looks_like_phone(joined):
        return True
    if len(non_empty) <= 3 and not re.match(r"^\d{1,2}[:.]\d{2}", non_empty[0]):
        alpha_words = sum(1 for v in non_empty if re.search(r"[а-яa-z]", v, re.I))
        if alpha_words >= 1:
            return True
    return False


def _detect_format(raw: pd.DataFrame) -> str:
    header_row = _find_header_row(raw)
    if header_row is not None:
        row_vals = [_normalize(v) for v in raw.iloc[header_row].tolist()]
        if any("id заказа" in v or "широта подачи" in v for v in row_vals):
            return "system"
    return "manual"


def _build_header_index(headers: List[str]) -> dict:
    """Построить индексы колонок с учётом дублей (откуда/куда короткие и полные)."""
    idx = {}
    for i, h in enumerate(headers):
        n = _normalize(h)
        if n == "id заказа":
            idx["id"] = i
        elif n in ("ф.и.о. инвалида", "клиент", "фио", "пассажир"):
            idx["client"] = i
        elif n in ("номер тел.", "телефон", "номер тел"):
            idx["phone"] = i
        elif n == "статус":
            idx["status"] = i
        elif n == "водитель":
            idx["driver"] = i
        elif n == "адрес подачи":
            idx["from_full"] = i
        elif n == "откуда" and "from_short" not in idx:
            idx["from_short"] = i
        elif n == "широта подачи":
            idx["p_lat"] = i
        elif n == "долгота подачи":
            idx["p_lon"] = i
        elif n == "адрес высадки":
            idx["to_full"] = i
        elif n == "куда" and "to_short" not in idx:
            idx["to_short"] = i
        elif n == "широта высадки":
            idx["d_lat"] = i
        elif n == "долгота высадки":
            idx["d_lon"] = i
        elif n in ("время",) or ("время" in n and "подач" in n):
            idx["time"] = i
        elif "сопровожд" in n or n == "без сопр":
            idx["no_escort"] = i
    return idx


def _cell(row, idx: dict, key: str):
    if key not in idx:
        return None
    return row.iloc[idx[key]]


def _is_order_row(row, idx: dict) -> bool:
    order_id = _cell(row, idx, "id")
    if pd.isna(order_id):
        return False
    s = str(order_id).strip()
    return s.startswith("order_") or (s.isdigit() and len(s) > 5)


def _parse_system_export(raw: pd.DataFrame) -> pd.DataFrame:
    header_row = _find_header_row(raw)
    if header_row is None:
        raise ValueError("Не удалось найти строку заголовков в системной выгрузке")

    headers = raw.iloc[header_row].tolist()
    idx = _build_header_index(headers)

    records = []
    for ri in range(header_row + 1, len(raw)):
        row = raw.iloc[ri]
        if not _is_order_row(row, idx):
            continue

        from_addr = pick_address(_cell(row, idx, "from_full"), _cell(row, idx, "from_short"))
        to_addr = pick_address(_cell(row, idx, "to_full"), _cell(row, idx, "to_short"))

        no_escort_raw = _cell(row, idx, "no_escort")
        no_escort = False
        if pd.notna(no_escort_raw):
            no_escort = str(no_escort_raw).strip().lower() in ("без сопр", "да", "1", "true", "yes")

        records.append({
            "ID_заказа": str(_cell(row, idx, "id")).strip(),
            "Клиент": clean_name(_cell(row, idx, "client")),
            "Телефон": clean_phone(_cell(row, idx, "phone")),
            "Статус": _cell(row, idx, "status"),
            "Водитель": _cell(row, idx, "driver"),
            "Откуда": from_addr,
            "Куда": to_addr,
            "Широта_подачи": _cell(row, idx, "p_lat"),
            "Долгота_подачи": _cell(row, idx, "p_lon"),
            "Широта_высадки": _cell(row, idx, "d_lat"),
            "Долгота_высадки": _cell(row, idx, "d_lon"),
            "Время": _cell(row, idx, "time"),
            "Без_сопровождения": no_escort,
        })

    if not records:
        raise ValueError("Не найдено ни одного заказа в системной выгрузке")

    return _finalize_orders_df(pd.DataFrame(records))


def _parse_manual_distribution(raw: pd.DataFrame) -> pd.DataFrame:
    records = []
    current_driver = None

    for _, row in raw.iterrows():
        vals = [str(v).strip() if pd.notna(v) else "" for v in row.tolist()]
        non_empty = [v for v in vals if v]

        if not non_empty:
            continue

        if len(non_empty) <= 4 and _looks_like_driver_header(non_empty):
            current_driver = non_empty[0] if not _looks_like_phone(non_empty[0]) else " ".join(non_empty[:2])
            continue

        if current_driver is None:
            continue

        rec = {
            "assigned_driver": current_driver,
            "Клиент": clean_name(non_empty[0] if len(non_empty) > 0 else ""),
            "Телефон": clean_phone(non_empty[1] if len(non_empty) > 1 else ""),
            "Время": non_empty[2] if len(non_empty) > 2 else "",
            "Откуда": clean_address(non_empty[3] if len(non_empty) > 3 else ""),
            "Куда": clean_address(non_empty[4] if len(non_empty) > 4 else ""),
        }

        floats = []
        for v in vals:
            try:
                f = float(str(v).replace(",", "."))
                if 40 < f < 60:
                    floats.append(f)
            except ValueError:
                pass
        if len(floats) >= 4:
            rec["Широта_подачи"], rec["Долгота_подачи"] = floats[0], floats[1]
            rec["Широта_высадки"], rec["Долгота_высадки"] = floats[2], floats[3]
        elif len(floats) >= 2:
            rec["Широта_подачи"], rec["Долгота_подачи"] = floats[0], floats[1]

        records.append(rec)

    if not records:
        raise ValueError("Не удалось распознать заказы в ручном формате")

    df = pd.DataFrame(records)
    df["ID_заказа"] = [f"M{i+1}" for i in range(len(df))]
    return _finalize_orders_df(df)


def _finalize_orders_df(df: pd.DataFrame) -> pd.DataFrame:
    for col in ["Широта_подачи", "Долгота_подачи", "Широта_высадки", "Долгота_высадки"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    if "Время" in df.columns:
        df["time_minutes"] = df["Время"].apply(_parse_time_to_minutes)
    else:
        df["time_minutes"] = None

    df = df.dropna(subset=["Широта_подачи", "Долгота_подачи", "Широта_высадки", "Долгота_высадки", "time_minutes"])

    if "Без_сопровождения" not in df.columns:
        df["Без_сопровождения"] = False

    dedup_cols = ["assigned_driver", "Клиент", "Телефон", "Время", "Откуда", "Куда"]
    present = [c for c in dedup_cols if c in df.columns]
    if present:
        df = df.drop_duplicates(subset=present, keep="first")

    df = df.reset_index(drop=True)
    return df


def parse_orders_file(path_or_buffer) -> Tuple[pd.DataFrame, str]:
    raw = pd.read_excel(path_or_buffer, sheet_name=0, header=None)
    fmt = _detect_format(raw)

    if fmt == "system":
        df = _parse_system_export(raw)
    else:
        df = _parse_manual_distribution(raw)

    return df, fmt
