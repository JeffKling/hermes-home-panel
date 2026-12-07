"""Settings book API: admin PIN, settings changes, calendars, iCloud sign-in, about.

All routes except status/unlock need the X-Admin-Token from a successful unlock.
The PIN hash comes from secrets.env (PANEL_ADMIN_PIN, set with `sudo panel-cal secret pin`).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import secrets
import shutil
import socket
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Header, HTTPException, Request

from app import settings as st
from app.cal import google, icloud
from app.cal import service as calendar_service
from app.cal.common import INKS, Calendar, load_selection, save_selection

router = APIRouter(prefix="/api/admin")

SESSION_SECONDS = 5 * 60        # sliding; the book also locks itself when closed
MAX_TRIES, LOCKOUT = 5, 5 * 60

_tokens: dict[str, float] = {}
_fails = {"count": 0, "until": 0.0}


# ---- PIN --------------------------------------------------------------------------
def _pin_hash() -> str:
    return os.environ.get("PANEL_ADMIN_PIN", "")


def _check_pin(pin: str) -> bool:
    try:
        algo, iters, salt, want = _pin_hash().split(":")
        if algo != "pbkdf2_sha256":
            return False
        got = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), int(iters)).hex()
        return hmac.compare_digest(got, want)
    except ValueError:
        return False


def require(token: str | None) -> None:
    now = time.time()
    for t, exp in list(_tokens.items()):
        if exp < now:
            del _tokens[t]
    if not token or token not in _tokens:
        raise HTTPException(status_code=401, detail="locked")
    _tokens[token] = now + SESSION_SECONDS


@router.get("/status")
def status() -> dict[str, Any]:
    return {"pin_set": bool(_pin_hash()), "locked_for": max(0, int(_fails["until"] - time.time()))}


@router.post("/unlock")
async def unlock(body: dict[str, Any]) -> dict[str, Any]:
    if not _pin_hash():
        raise HTTPException(status_code=409, detail="no PIN set: sudo panel-cal secret pin")
    if time.time() < _fails["until"]:
        raise HTTPException(status_code=429, detail=f"too many tries; wait {int(_fails['until'] - time.time())}s")
    pin = str(body.get("pin", ""))
    ok = pin.isdigit() and 4 <= len(pin) <= 12 and await asyncio.to_thread(_check_pin, pin)
    if not ok:
        _fails["count"] += 1
        if _fails["count"] >= MAX_TRIES:
            _fails.update(count=0, until=time.time() + LOCKOUT)
        raise HTTPException(status_code=403, detail="wrong PIN")
    _fails["count"] = 0
    token = secrets.token_urlsafe(24)
    _tokens[token] = time.time() + SESSION_SECONDS
    return {"token": token, "seconds": SESSION_SECONDS}


@router.post("/lock")
def lock(x_admin_token: str | None = Header(default=None)) -> dict[str, bool]:
    _tokens.pop(x_admin_token or "", None)
    return {"ok": True}


# ---- Settings -----------------------------------------------------------------------
def _effective(request: Request) -> dict[str, Any]:
    return request.app.state.load_config()


@router.get("/settings")
def get_settings(request: Request, x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    require(x_admin_token)
    return {"values": st.editable_values(_effective(request)), "about": _about(request), "accounts": _accounts()}


@router.post("/settings")
def save_settings(request: Request, body: dict[str, Any], x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    require(x_admin_token)
    try:
        st.apply_patch(body.get("patch", {}))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    request.app.state.settings_changed()
    return {"values": st.editable_values(_effective(request))}


# ---- Calendars -----------------------------------------------------------------------
@router.get("/calendars")
async def get_calendars(refresh: bool = False, x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    require(x_admin_token)
    selected = load_selection()
    rows = [{"provider": c.provider, "id": c.id, "name": c.name, "label": (c.label or c.name).strip(),
             "ink": c.ink, "show": c.show} for c in selected]
    errors: dict[str, str] = {}
    if refresh:  # add calendars the accounts have that aren't in the list yet (hidden)
        have = {(r["provider"], r["id"]) for r in rows}
        for name, mod, ready in (("icloud", icloud, icloud.configured()), ("google", google, google.configured())):
            if not ready:
                continue
            try:
                for c in await asyncio.to_thread(mod.list_calendars):
                    if (c.provider, c.id) not in have:
                        rows.append({"provider": c.provider, "id": c.id, "name": c.name, "label": c.name,
                                     "ink": INKS[len(rows) % len(INKS)], "show": False})
            except Exception as exc:  # noqa: BLE001
                errors[name] = str(exc)[:200]
    return {"calendars": rows, "inks": INKS, "errors": errors}


@router.post("/calendars")
def save_calendars(body: dict[str, Any], x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    require(x_admin_token)
    rows = body.get("calendars")
    if not isinstance(rows, list) or len(rows) > 50:
        raise HTTPException(status_code=400, detail="bad list")
    out = []
    for r in rows:
        try:
            prov, cid = r["provider"], r["id"]
            label, ink, show = str(r.get("label", "")).strip(), r.get("ink"), r.get("show")
        except (KeyError, TypeError):
            raise HTTPException(status_code=400, detail="bad calendar row") from None
        if prov not in ("icloud", "google") or not isinstance(cid, str) or len(cid) > 500:
            raise HTTPException(status_code=400, detail="bad calendar id")
        if ink not in INKS or not isinstance(show, bool) or len(label) > 30:
            raise HTTPException(status_code=400, detail="label up to 30 characters, ink from the list")
        out.append(Calendar(prov, cid, str(r.get("name", label))[:100], label=label, ink=ink, show=show))
    save_selection(out)
    calendar_service.clear_cache()
    return {"ok": True, "count": sum(c.show for c in out)}


# ---- Accounts -------------------------------------------------------------------------
def _accounts() -> dict[str, Any]:
    return {
        "icloud": {"connected": icloud.configured(), "user": icloud.user()},
        "google": {"connected": google.configured(), "user": google.account()},
    }


@router.post("/icloud")
async def icloud_signin(body: dict[str, Any], x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    require(x_admin_token)
    user = str(body.get("user", "")).strip()
    pw = "".join(str(body.get("password", "")).split())
    if "@" not in user or len(pw) < 16:
        raise HTTPException(status_code=400, detail="Apple ID email and the 16-letter app-specific password")
    try:
        found = await asyncio.to_thread(icloud.test_login, user, pw)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"iCloud refused the sign-in ({str(exc)[:120]})") from None
    icloud.save_login(user, pw)
    calendar_service.clear_cache()
    return {"ok": True, "calendars": found}


# ---- Location search ---------------------------------------------------------------------
@router.get("/geocode")
async def geocode(q: str, x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    require(x_admin_token)
    if not 2 <= len(q) <= 60:
        raise HTTPException(status_code=400, detail="type at least 2 letters")
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get("https://geocoding-api.open-meteo.com/v1/search",
                             params={"name": q, "count": 6, "language": "en", "format": "json"})
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail="place search unavailable")
    out = []
    for p in r.json().get("results", []) or []:
        parts = [p.get("name"), p.get("admin1"), p.get("country_code")]
        out.append({"label": ", ".join(x for x in parts if x), "name": f"{p.get('name')}, {p.get('admin1') or p.get('country_code', '')}".strip(", "),
                    "latitude": p.get("latitude"), "longitude": p.get("longitude"), "timezone": p.get("timezone")})
    return {"results": out}


# ---- About ---------------------------------------------------------------------------------
def _about(request: Request) -> dict[str, Any]:
    app_dir = Path(__file__).resolve().parent
    try:
        version = (app_dir / "VERSION").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        version = "development"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))  # no packet is sent; just picks the LAN interface
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        ip = ""
    try:
        up = float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError):
        up = 0
    photos_dir = Path(os.environ.get("PANEL_PHOTOS", "/var/lib/hermes-panel/photos"))
    manifest = photos_dir / "nextcloud" / ".manifest.json"
    try:
        photo_count = len(json.loads(manifest.read_text(encoding="utf-8")))
        photo_sync = int(manifest.stat().st_mtime)
    except (FileNotFoundError, ValueError):
        photo_count, photo_sync = 0, 0
    try:
        update = json.loads((st.STATE_DIR / "update-status.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        update = {}
    update["pending"] = (st.STATE_DIR / "update-request").exists()
    disk = shutil.disk_usage("/")
    return {
        "hostname": socket.gethostname(), "ip": ip, "version": version,
        "uptime_hours": round(up / 3600, 1), "disk_free_gb": round(disk.free / 1e9, 1),
        "photos": photo_count, "photo_sync": photo_sync, "update": update,
    }


@router.post("/update-now")
def update_now(x_admin_token: str | None = Header(default=None)) -> dict[str, bool]:
    """Ask the root updater (hermes-panel-update.path) to check right away."""
    require(x_admin_token)
    (st.STATE_DIR / "update-request").write_text(str(int(time.time())), encoding="utf-8")
    return {"ok": True}
