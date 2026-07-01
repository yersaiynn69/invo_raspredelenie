# -*- coding: utf-8 -*-
"""FastAPI приложение InvoTaxi Router."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import DEFAULT_CONFIG, RouterConfig
from core.optimize import optimize_all_routes
from core.router import build_routes
from dataio.parse_drivers import parse_drivers_file
from dataio.parse_orders import parse_orders_file
from dataio.report import generate_report_bytes, _build_detail_sheet, _build_driver_summary
from dataio.sanity import (
    apply_coordinate_fixes,
    check_driver_coordinates,
    check_order_coordinates,
)

app = FastAPI(title="InvoTaxi Router", version="1.0.0")
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "app" / "templates")

# In-memory session (single-user local app)
_session: Dict[str, Any] = {
    "config": DEFAULT_CONFIG,
    "drivers_df": None,
    "orders_df": None,
    "orders_format": None,
    "geo_anomalies": [],
    "manual_fixes": [],
    "driver_routes": None,
    "unassigned": [],
    "anomalous": [],
    "route_stats": {},
}


class ConfigUpdate(BaseModel):
    service_time_min: Optional[int] = None
    time_window_slack: Optional[int] = None
    radii_km: Optional[List[float]] = None
    idle_gap_threshold_min: Optional[int] = None
    max_sane_city_distance_km: Optional[float] = None
    road_winding_factor: Optional[float] = None
    avg_speed_kmh: Optional[float] = None
    old_bridge_lat: Optional[float] = None
    old_bridge_lon: Optional[float] = None
    new_bridge_lat: Optional[float] = None
    new_bridge_lon: Optional[float] = None
    bbox_lat_min: Optional[float] = None
    bbox_lat_max: Optional[float] = None
    bbox_lon_min: Optional[float] = None
    bbox_lon_max: Optional[float] = None
    use_all_drivers: Optional[bool] = None


class CoordinateFix(BaseModel):
    entity_type: str
    entity_id: str
    field: str
    lat: float
    lon: float
    orig_lat: Optional[float] = None
    orig_lon: Optional[float] = None
    label: Optional[str] = None


class RouteRequest(BaseModel):
    fixes: List[CoordinateFix] = []


def _df_preview(df, limit=50) -> List[dict]:
    if df is None:
        return []
    preview = df.head(limit).copy()
    for col in preview.columns:
        if preview[col].dtype == "object":
            preview[col] = preview[col].astype(str)
    preview = preview.where(preview.notna(), None)
    return preview.to_dict(orient="records")


def _routes_to_json(driver_routes, orders_df, drivers_df) -> dict:
    if driver_routes is None:
        return {"summary": [], "detail": []}

    summary_df = _build_driver_summary(driver_routes, drivers_df)
    detail_df = _build_detail_sheet(driver_routes, orders_df)

    return {
        "summary": summary_df.to_dict(orient="records"),
        "detail": detail_df.to_dict(orient="records"),
        "stats": _session.get("route_stats", {}),
    }


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/api/config")
async def get_config():
    return _session["config"].to_dict()


@app.put("/api/config")
async def update_config(body: ConfigUpdate):
    data = _session["config"].to_dict()
    for k, v in body.model_dump(exclude_none=True).items():
        data[k] = v
    _session["config"] = RouterConfig.from_dict(data)
    return _session["config"].to_dict()


@app.post("/api/upload")
async def upload_files(
    drivers_file: UploadFile = File(...),
    orders_file: UploadFile = File(...),
):
    drivers_bytes = await drivers_file.read()
    orders_bytes = await orders_file.read()

    import io
    orders_df, orders_fmt = parse_orders_file(io.BytesIO(orders_bytes))
    drivers_df = parse_drivers_file(io.BytesIO(drivers_bytes), orders_df)

    _session["orders_df"] = orders_df
    _session["orders_format"] = orders_fmt
    _session["drivers_df"] = drivers_df
    _session["driver_routes"] = None
    _session["unassigned"] = []
    _session["anomalous"] = []
    _session["manual_fixes"] = []

    config = _session["config"]
    anomalies = check_order_coordinates(orders_df, config) + check_driver_coordinates(drivers_df, config)
    _session["geo_anomalies"] = [a.to_dict() for a in anomalies]

    return {
        "orders_format": orders_fmt,
        "orders_count": len(orders_df),
        "drivers_count": len(drivers_df),
        "orders_preview": _df_preview(orders_df),
        "drivers_preview": _df_preview(drivers_df),
        "geo_anomalies": _session["geo_anomalies"],
    }


@app.post("/api/parse")
async def parse_only():
    """Re-run sanity check after config change."""
    orders_df = _session.get("orders_df")
    drivers_df = _session.get("drivers_df")
    if orders_df is None or drivers_df is None:
        return JSONResponse({"error": "Сначала загрузите файлы"}, status_code=400)

    config = _session["config"]
    anomalies = check_order_coordinates(orders_df, config) + check_driver_coordinates(drivers_df, config)
    _session["geo_anomalies"] = [a.to_dict() for a in anomalies]

    return {
        "orders_count": len(orders_df),
        "drivers_count": len(drivers_df),
        "geo_anomalies": _session["geo_anomalies"],
    }


@app.post("/api/route")
async def run_routing(body: RouteRequest):
    orders_df = _session.get("orders_df")
    drivers_df = _session.get("drivers_df")
    if orders_df is None or drivers_df is None:
        return JSONResponse({"error": "Сначала загрузите файлы"}, status_code=400)

    config = _session["config"]
    fixes = [f.model_dump() for f in body.fixes]

    if fixes:
        orders_df, drivers_df = apply_coordinate_fixes(orders_df, drivers_df, fixes)
        _session["orders_df"] = orders_df
        _session["drivers_df"] = drivers_df
        _session["manual_fixes"] = fixes

    t0 = time.time()
    driver_routes, unassigned, anomalous = build_routes(
        orders_df, drivers_df, config=config, verbose=False
    )
    optimize_all_routes(driver_routes, verbose=False)
    elapsed = time.time() - t0

    used = sum(1 for r in driver_routes.values() if r.blocks)
    assigned = sum(r.n_orders() for r in driver_routes.values())

    _session["driver_routes"] = driver_routes
    _session["unassigned"] = unassigned
    _session["anomalous"] = anomalous
    _session["route_stats"] = {
        "used_drivers": used,
        "total_drivers": len(drivers_df),
        "assigned_orders": assigned,
        "unassigned_count": len(unassigned),
        "anomalous_count": len(anomalous),
        "elapsed_sec": round(elapsed, 2),
    }

    return _routes_to_json(driver_routes, orders_df, drivers_df)


@app.post("/api/export")
async def export_excel():
    if _session.get("driver_routes") is None:
        return JSONResponse({"error": "Сначала выполните маршрутизацию"}, status_code=400)

    content = generate_report_bytes(
        driver_routes=_session["driver_routes"],
        orders_df=_session["orders_df"],
        drivers_df=_session["drivers_df"],
        config=_session["config"],
        unassigned=_session["unassigned"],
        anomalous=_session["anomalous"],
        geo_anomalies=_session.get("geo_anomalies", []),
        manual_fixes=_session.get("manual_fixes", []),
    )

    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="invotaxi_routes.xlsx"'},
    )
