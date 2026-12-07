"""Merge the selected calendars into one cached event list for the panel."""

from __future__ import annotations

import os
import threading
import time
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from . import google, icloud
from .common import Calendar, Event, load_selection, window

PROVIDERS = {"icloud": icloud, "google": google}
TTL = 5 * 60            # refresh at most every 5 minutes
SAMPLE = os.environ.get("PANEL_CAL_SAMPLE") == "1"   # dev/preview only

_lock = threading.Lock()
_cache: dict[tuple[str, int], dict[str, Any]] = {}


def _sample(tz: ZoneInfo, start: datetime, days: int) -> tuple[list[Calendar], list[Event]]:
    cals = [Calendar("google", "family", "Family", ink="#7a2a1f"),
            Calendar("icloud", "jeff", "Jeff", ink="#2b4570"),
            Calendar("google", "school", "School", ink="#2f5a3a")]
    d0 = start.date()

    def at(day: int, h: int, m: int = 0) -> str:
        return datetime(d0.year, d0.month, d0.day, h, m, tzinfo=tz).__add__(timedelta(days=day)).isoformat()

    raw = [
        (0, "Family", "Trash & recycling out", at(0, 7), at(0, 7, 15), False, ""),
        (0, "Jeff", "Dentist", at(0, 16, 30), at(0, 17, 15), False, "Hopewell"),
        (0, "Family", "Dinner at Grandma's", at(0, 18, 30), at(0, 20), False, ""),
        (1, "School", "Early dismissal", (d0 + timedelta(days=1)).isoformat(), (d0 + timedelta(days=2)).isoformat(), True, ""),
        (1, "Jeff", "Switch maintenance window", at(1, 21), at(1, 23), False, ""),
        (2, "Family", "Soccer practice", at(2, 17, 30), at(2, 19), False, "Field 3"),
        (3, "Family", "Movie night", at(3, 19), at(3, 21), False, ""),
        (4, "School", "Winter concert", at(4, 18), at(4, 19, 30), False, "HS auditorium"),
        (5, "Family", "Christmas tree farm", at(5, 10), at(5, 13), False, ""),
        (6, "Jeff", "Oil change", at(6, 9), at(6, 10), False, ""),
    ]
    key = {c.name: c.key for c in cals}
    evs = [Event(key[c], t, s, e, ad, loc) for _, c, t, s, e, ad, loc in raw]
    return cals, [e for e in evs if e.start[:10] < (d0 + timedelta(days=days)).isoformat()]


def get_events(tz: ZoneInfo, days: int = 7, start_day: date | None = None) -> dict[str, Any]:
    start, end = window(tz, days, start_day)
    ck = (start.date().isoformat(), days)
    with _lock:
        hit = _cache.get(ck)
        if hit and time.time() - hit["at"] < TTL:
            return hit["data"]

    if SAMPLE:
        cals, evs = _sample(tz, start, days)
        errors: dict[str, str] = {}
    else:
        cals = [c for c in load_selection() if c.show]
        evs, errors = [], {}
        for name, mod in PROVIDERS.items():
            mine = [c for c in cals if c.provider == name]
            if not mine:
                continue
            try:
                evs.extend(mod.events(mine, start, end, tz))
            except Exception as exc:  # noqa: BLE001 - one bad source must not blank the panel
                errors[name] = str(exc)[:200]
                stale = hit["data"] if hit else None
                if stale:  # keep that provider's last good events
                    keys = {c.key for c in mine}
                    evs.extend(Event(**e) for e in stale["events"] if e["cal"] in keys)

    evs.sort(key=lambda e: (e.start[:10], not e.all_day, e.start, e.title.lower()))
    data = {
        "start": start.date().isoformat(),
        "days": days,
        "calendars": [c.to_public() for c in cals],
        "events": [e.to_dict() for e in evs],
        "errors": errors,
        "fetched": int(time.time()),
    }
    with _lock:
        _cache[ck] = {"at": time.time(), "data": data}
        if len(_cache) > 20:  # week paging adds keys; keep it small
            for k in sorted(_cache, key=lambda k: _cache[k]["at"])[:-10]:
                _cache.pop(k, None)
    return data


def clear_cache() -> None:
    with _lock:
        _cache.clear()
