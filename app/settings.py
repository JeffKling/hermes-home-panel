"""Panel settings: repo YAML gives the defaults, changes made on the panel win.

Changes made in the Settings book are stored in /var/lib/hermes-panel/settings.json.
install-panel.sh never touches that file, so they survive updates. Only the fields
listed in FIELDS can be changed from the panel, and every value is checked.
"""

from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
from typing import Any, Callable

STATE_DIR = Path(os.environ.get("PANEL_STATE", "/var/lib/hermes-panel"))
SETTINGS_FILE = STATE_DIR / "settings.json"


def _bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    raise ValueError("must be on or off")


def _int(lo: int, hi: int) -> Callable[[Any], int]:
    def check(v: Any) -> int:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or int(v) != v or not lo <= v <= hi:
            raise ValueError(f"must be a whole number {lo}-{hi}")
        return int(v)
    return check


def _float(lo: float, hi: float) -> Callable[[Any], float]:
    def check(v: Any) -> float:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise ValueError(f"must be between {lo} and {hi}")
        return round(float(v), 4)
    return check


def _choice(*opts: str) -> Callable[[Any], str]:
    def check(v: Any) -> str:
        if v not in opts:
            raise ValueError(f"must be one of {', '.join(o or '(none)' for o in opts)}")
        return v
    return check


def _hhmm(v: Any) -> str:
    if v == "":
        return ""  # blanking off
    if not isinstance(v, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
        raise ValueError("must be HH:MM (24h) or empty")
    return v


def _text(maxlen: int) -> Callable[[Any], str]:
    def check(v: Any) -> str:
        if not isinstance(v, str) or len(v.strip()) > maxlen:
            raise ValueError(f"must be text up to {maxlen} characters")
        return v.strip()
    return check


def _tz(v: Any) -> str:
    from zoneinfo import ZoneInfo

    if not isinstance(v, str):
        raise ValueError("must be a time zone name")
    ZoneInfo(v)  # raises if unknown
    return v


# dotted path -> validator. Nothing else can be written from the panel.
FIELDS: dict[str, Callable[[Any], Any]] = {
    "ambient.theme": _choice("parchment", ""),
    "ambient.clock_24h": _bool,
    "ambient.photo_interval_seconds": _int(10, 600),
    "ambient.photo_opacity": _float(0.0, 1.0),
    "calendars.agenda_days": _int(1, 7),
    "modules.calendar": _bool,
    "modules.lists": _bool,
    "modules.chores": _bool,
    "modules.smart_home": _bool,
    "modules.homelab_status": _bool,
    "screen.blank_start": _hhmm,
    "screen.blank_end": _hhmm,
    "screen.wake_minutes": _int(1, 30),
    "location.name": _text(60),
    "location.latitude": _float(-90, 90),
    "location.longitude": _float(-180, 180),
    "location.temperature_unit": _choice("fahrenheit", "celsius"),
    "panel.timezone": _tz,
    "updates.auto": _bool,
    "updates.every": _choice("15m", "1h", "daily"),
    "updates.at": _hhmm,
}


def _set(d: dict, dotted: str, value: Any) -> None:
    keys = dotted.split(".")
    for k in keys[:-1]:
        if not isinstance(d.get(k), dict):
            d[k] = {}
        d = d[k]
    d[keys[-1]] = value


def _get(d: dict, dotted: str, default: Any = None) -> Any:
    for k in dotted.split("."):
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d


def load_overrides() -> dict[str, Any]:
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def merge(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """Repo config with panel overrides applied (only whitelisted fields)."""
    out = copy.deepcopy(base)
    for dotted in FIELDS:
        val = _get(overrides, dotted, _MISSING)
        if val is not _MISSING:
            _set(out, dotted, val)
    return out


_MISSING = object()


def apply_patch(patch: dict[str, Any]) -> dict[str, Any]:
    """Validate {dotted.path: value} and save. Returns the saved overrides. Raises ValueError."""
    if not isinstance(patch, dict) or not patch:
        raise ValueError("nothing to change")
    clean: dict[str, Any] = {}
    errors = []
    for k, v in patch.items():
        check = FIELDS.get(k)
        if not check:
            errors.append(f"{k}: not changeable from the panel")
            continue
        try:
            clean[k] = check(v)
        except (ValueError, KeyError) as exc:
            errors.append(f"{k}: {exc}")
    if errors:
        raise ValueError("; ".join(errors))
    data = load_overrides()
    for k, v in clean.items():
        _set(data, k, v)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(SETTINGS_FILE)
    return data


def editable_values(cfg: dict[str, Any]) -> dict[str, Any]:
    """Current value of every editable field, for the Settings book."""
    defaults = {
        "ambient.theme": "", "ambient.clock_24h": False, "ambient.photo_interval_seconds": 30,
        "ambient.photo_opacity": 0.32, "calendars.agenda_days": 4, "screen.blank_start": "",
        "screen.blank_end": "", "screen.wake_minutes": 2, "location.temperature_unit": "fahrenheit",
        "panel.timezone": "America/New_York", "updates.auto": False, "updates.every": "daily",
        "updates.at": "03:15",
    }
    return {k: _get(cfg, k, defaults.get(k, False if k.startswith("modules.") else "")) for k in FIELDS}
