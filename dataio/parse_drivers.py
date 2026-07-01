# -*- coding: utf-8 -*-
"""Парсер файла водителей."""

from __future__ import annotations

import re
from typing import Optional

import pandas as pd

DRIVER_COLUMN_ALIASES = {
    "ID": ["id", "ид", "id водителя"],
    "Имя": ["имя", "фио", "водитель", "name"],
    "Телефон": ["телефон", "phone"],
    "Email": ["email", "e-mail", "почта"],
    "Регион": ["регион", "район", "region"],
    "Модель": ["модель", "модель машины", "авто"],
    "Гос_номер": ["гос. номер", "гос номер", "номер", "госномер"],
    "Вместимость": ["вместимость", "capacity"],
    "Онлайн": ["онлайн", "online"],
    "Статус": ["статус", "status"],
    "Рейтинг": ["рейтинг", "rating"],
    "Широта": ["широта", "lat", "latitude"],
    "Долгота": ["долгота", "lon", "longitude"],
}


def _normalize_col(name) -> str:
    if pd.isna(name):
        return ""
    return re.sub(r"\s+", " ", str(name).strip().lower())


def _map_columns(df: pd.DataFrame) -> pd.DataFrame:
    col_map = {}
    for col in df.columns:
        norm = _normalize_col(col)
        for target, aliases in DRIVER_COLUMN_ALIASES.items():
            if norm == target.lower() or norm in aliases:
                col_map[col] = target
                break
    return df.rename(columns=col_map)


def _region_centroids(drivers_df: pd.DataFrame) -> dict:
    centroids = {}
    grouped = drivers_df.dropna(subset=["Широта", "Долгота"]).groupby("Регион")
    for region, grp in grouped:
        if pd.isna(region) or str(region).strip() == "":
            continue
        centroids[str(region)] = (
            float(grp["Широта"].mean()),
            float(grp["Долгота"].mean()),
        )
    return centroids


def _apply_driver_fallbacks(drivers_df: pd.DataFrame, orders_df: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    df = drivers_df.copy()
    df["start_lat"] = pd.to_numeric(df.get("Широта"), errors="coerce")
    df["start_lon"] = pd.to_numeric(df.get("Долгота"), errors="coerce")

    centroids = _region_centroids(df)

    order_region_centroids = {}
    if orders_df is not None and "Регион" in orders_df.columns:
        for region in orders_df["Регион"].dropna().unique():
            r = str(region)
            sub = orders_df[orders_df["Регион"] == region]
            if "Широта_подачи" in sub.columns:
                lats = pd.to_numeric(sub["Широта_подачи"], errors="coerce").dropna()
                lons = pd.to_numeric(sub["Долгота_подачи"], errors="coerce").dropna()
                if len(lats) > 0:
                    order_region_centroids[r] = (float(lats.mean()), float(lons.mean()))

    for idx, row in df.iterrows():
        if pd.notna(row["start_lat"]) and pd.notna(row["start_lon"]):
            continue
        region = str(row.get("Регион", "")).strip()
        if region in centroids:
            df.at[idx, "start_lat"] = centroids[region][0]
            df.at[idx, "start_lon"] = centroids[region][1]
        elif region in order_region_centroids:
            df.at[idx, "start_lat"] = order_region_centroids[region][0]
            df.at[idx, "start_lon"] = order_region_centroids[region][1]

    if df["start_lat"].isna().any():
        known = df.dropna(subset=["start_lat", "start_lon"])
        if len(known) > 0:
            fallback_lat = float(known["start_lat"].mean())
            fallback_lon = float(known["start_lon"].mean())
            df["start_lat"] = df["start_lat"].fillna(fallback_lat)
            df["start_lon"] = df["start_lon"].fillna(fallback_lon)

    df["Вместимость"] = pd.to_numeric(df.get("Вместимость", 4), errors="coerce").fillna(4).astype(int)
    return df


def parse_drivers_file(path_or_buffer, orders_df: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    raw = pd.read_excel(path_or_buffer, sheet_name=0)
    df = _map_columns(raw)

    required = ["ID", "Имя"]
    for col in required:
        if col not in df.columns:
            raise ValueError(f"В файле водителей не найдена колонка: {col}")

    df = df.dropna(subset=["ID"]).copy()
    df["ID"] = df["ID"].astype(str)

    if "Регион" not in df.columns:
        df["Регион"] = ""

    return _apply_driver_fallbacks(df, orders_df)
