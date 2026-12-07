"""Hermes Home Panel - hub web app (ambient screen, launcher, calendars).

Runs as the `panel` system user, bound to 127.0.0.1 only. Calendar secrets come
from the environment (secrets.env) and are never returned to the browser.
"""

from __future__ import annotations

import asyncio
import os
import time
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import yaml
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from zoneinfo import ZoneInfo

from app import admin, settings
from app.cal import service as calendar_service

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = Path(os.environ.get("PANEL_CONFIG", "/etc/hermes-panel/panel.yaml"))
PHOTO_DIR = Path(os.environ.get("PANEL_PHOTOS", "/var/lib/hermes-panel/photos"))
PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
WEATHER_TTL = 15 * 60  # seconds between Open-Meteo calls

app = FastAPI(title="Hermes Home Panel", docs_url=None, redoc_url=None)

_weather_cache: dict[str, Any] = {"at": 0.0, "data": None}

# Changes whenever the installed page files change; open panels reload themselves when it does.
BUILD = str(int(max(p.stat().st_mtime for p in (APP_DIR / "static").rglob("*") if p.is_file())))


def load_config() -> dict[str, Any]:
    """Repo YAML (defaults) with Settings-book changes on top, read fresh each call."""
    try:
        with CONFIG_PATH.open(encoding="utf-8") as fh:
            base = yaml.safe_load(fh) or {}
    except FileNotFoundError:
        base = {}
    return settings.merge(base, settings.load_overrides())


def settings_changed() -> None:
    """Drop caches that depend on settings (location -> weather, calendars)."""
    _weather_cache.update(at=0.0, data=None)
    calendar_service.clear_cache()


app.state.load_config = load_config
app.state.settings_changed = settings_changed
app.include_router(admin.router)


def public_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """Only the fields the browser needs. Never pass secrets or calendar sources."""
    panel = cfg.get("panel", {})
    loc = cfg.get("location", {})
    ambient = cfg.get("ambient", {})
    return {
        "panel": {
            "id": panel.get("id"),
            "hostname": panel.get("hostname"),
            "timezone": panel.get("timezone", "America/New_York"),
            "locale": panel.get("locale", "en-US"),
        },
        "location": {"name": loc.get("name", "")},
        "modules": cfg.get("modules", {}),
        "screen": {
            "blank_start": str(cfg.get("screen", {}).get("blank_start", "")),
            "blank_end": str(cfg.get("screen", {}).get("blank_end", "")),
            "wake_minutes": cfg.get("screen", {}).get("wake_minutes", 2),
        },
        "updates": {
            "auto": bool(cfg.get("updates", {}).get("auto", False)),
            "every": cfg.get("updates", {}).get("every", "daily"),
            "at": str(cfg.get("updates", {}).get("at", "03:15")) or "03:15",
        },
        "calendar": {"agenda_days": cfg.get("calendars", {}).get("agenda_days", 4)
                     if isinstance(cfg.get("calendars"), dict) else 4},
        "ambient": {
            "photo_interval_seconds": ambient.get("photo_interval_seconds", 30),
            "clock_24h": ambient.get("clock_24h", False),
            "theme": ambient.get("theme", ""),
            "photo_opacity": ambient.get("photo_opacity", None),
            "temperature_unit": loc.get("temperature_unit", "fahrenheit"),
        },
    }


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "config_found": CONFIG_PATH.exists(), "time": int(time.time()), "build": BUILD}


@app.get("/api/config")
def get_config() -> dict[str, Any]:
    return public_config(load_config())


@app.get("/api/weather")
async def get_weather() -> JSONResponse:
    now = time.time()
    if _weather_cache["data"] and now - _weather_cache["at"] < WEATHER_TTL:
        return JSONResponse(_weather_cache["data"])

    loc = load_config().get("location", {})
    lat, lon = loc.get("latitude"), loc.get("longitude")
    if lat is None or lon is None:
        raise HTTPException(status_code=503, detail="location not configured")

    unit = loc.get("temperature_unit", "fahrenheit")
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "forecast_days": 4,
        "temperature_unit": unit,
        "wind_speed_unit": "mph" if unit == "fahrenheit" else "kmh",
        "timezone": load_config().get("panel", {}).get("timezone", "auto"),
    }
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get("https://api.open-meteo.com/v1/forecast", params=params)
            resp.raise_for_status()
            data = resp.json()
    except (httpx.HTTPError, ValueError):
        if _weather_cache["data"]:  # serve stale rather than blank
            return JSONResponse({**_weather_cache["data"], "stale": True})
        raise HTTPException(status_code=502, detail="weather unavailable")

    _weather_cache.update(at=now, data=data)
    return JSONResponse(data)


@app.get("/api/photos")
def list_photos() -> dict[str, list[str]]:
    """Photos dropped in the folder by hand, plus the Nextcloud-synced ones in nextcloud/."""
    if not PHOTO_DIR.is_dir():
        return {"photos": []}
    names = []
    for p in PHOTO_DIR.rglob("*"):
        rel = p.relative_to(PHOTO_DIR)
        if (p.is_file() and p.suffix.lower() in PHOTO_EXTS and len(rel.parts) <= 2
                and not any(part.startswith(".") for part in rel.parts)):
            names.append(rel.as_posix())
    return {"photos": sorted(names)}


@app.get("/photos/{name:path}")
def get_photo(name: str) -> FileResponse:
    # Only files inside the photo folder (one subfolder deep), no dotfiles, no traversal.
    parts = name.split("/")
    if len(parts) > 2 or any(not p or p.startswith(".") or "\\" in p for p in parts):
        raise HTTPException(status_code=400, detail="bad name")
    path = (PHOTO_DIR / name).resolve()
    if PHOTO_DIR.resolve() not in path.parents or path.suffix.lower() not in PHOTO_EXTS or not path.is_file():
        raise HTTPException(status_code=404, detail="not found")
    return FileResponse(path, headers={"Cache-Control": "max-age=3600"})


@app.get("/api/calendar")
async def get_calendar(start: str | None = None, days: int = 7) -> dict[str, Any]:
    """Merged events from the selected calendars, start..start+days (panel time zone)."""
    if not load_config().get("modules", {}).get("calendar"):
        raise HTTPException(status_code=404, detail="calendar module off")
    days = max(1, min(days, 42))
    try:
        start_day = date.fromisoformat(start) if start else None
    except ValueError:
        raise HTTPException(status_code=400, detail="start must be YYYY-MM-DD") from None
    tz = ZoneInfo(load_config().get("panel", {}).get("timezone", "America/New_York"))
    return await asyncio.to_thread(calendar_service.get_events, tz, days, start_day)


app.mount("/", StaticFiles(directory=APP_DIR / "static", html=True), name="static")
