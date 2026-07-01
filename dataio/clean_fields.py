# -*- coding: utf-8 -*-
"""Очистка текстовых полей заказов."""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

_TYPO_FIXES = [
    (r"\bПромышленый\b", "Промышленный"),
    (r"\bМикрарайон\b", "Микрорайон"),
    (r"\bмикрарайон\b", "микрорайон"),
    (r"\bВладимрский\b", "Владимирского"),
    (r"\bБемахис\b", "Бембетова"),
    (r"\bжд вокзал\b", "ЖД вокзал"),
    (r"\bС Бейбарыс\b", "пр. Султана Бейбарыса"),
    (r"^Бейбарыс\b", "пр. Султана Бейбарыса"),
]

_DATETIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}")
_PANDAS_REPR_RE = re.compile(r"\nName:\s*\d+,\s*dtype:\s*object\s*$")
_PREFIX_RE = re.compile(r"^(откуда|куда)\s+", re.IGNORECASE)
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")


def _scalar(value: Any) -> Any:
    if isinstance(value, pd.Series):
        for v in value:
            if pd.notna(v) and str(v).strip():
                return v
        return value.iloc[0] if len(value) else None
    return value


def clean_phone(value: Any) -> str:
    v = _scalar(value)
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    s = _ZERO_WIDTH_RE.sub("", str(v).strip())
    digits = re.sub(r"\D", "", s)
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    if len(digits) == 10:
        return f"+7{digits}"
    if len(digits) == 11 and digits.startswith("7"):
        return f"+{digits}"
    return s


def clean_name(value: Any) -> str:
    v = _scalar(value)
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    s = _ZERO_WIDTH_RE.sub("", str(v).strip())
    return re.sub(r"\s+", " ", s)


def clean_address(value: Any) -> str:
    v = _scalar(value)
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""

    s = _ZERO_WIDTH_RE.sub("", str(v))
    s = _PANDAS_REPR_RE.sub("", s)
    s = _DATETIME_RE.sub("", s)

    parts = re.split(r"\n+", s)
    cleaned_parts = []
    for part in parts:
        part = part.strip()
        part = _PREFIX_RE.sub("", part)
        part = re.sub(r"\s+", " ", part).strip()
        if part and part.lower() not in ("nan", "none"):
            cleaned_parts.append(part)

    if not cleaned_parts:
        return ""

    for part in cleaned_parts:
        if part.startswith("Атырау,") or part.startswith("Атырау "):
            s = part
            break
    else:
        s = max(cleaned_parts, key=len)

    for pattern, repl in _TYPO_FIXES:
        s = re.sub(pattern, repl, s)

    return s.strip()


def pick_address(full_val: Any, short_val: Any) -> str:
    full = clean_address(full_val)
    short = clean_address(short_val)
    return full or short


def get_order_field(order: Any, *names: str, default: str = "") -> str:
    if isinstance(order, pd.Series):
        for name in names:
            if name in order.index:
                val = _scalar(order[name])
                if val is not None and not (isinstance(val, float) and pd.isna(val)):
                    s = str(val).strip()
                    if s and s.lower() != "nan":
                        return s
    elif isinstance(order, dict):
        for name in names:
            val = order.get(name)
            if val is not None and str(val).strip() and str(val).lower() != "nan":
                return str(val).strip()
    return default
