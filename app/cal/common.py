"""Shared pieces for calendar sources: paths, the event shape, the saved selection."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

STATE_DIR = Path(os.environ.get("PANEL_STATE", "/var/lib/hermes-panel"))
AUTH_DIR = STATE_DIR / "auth"               # OAuth tokens, panel-only (700)
SELECTION_FILE = STATE_DIR / "calendars.json"

# Ink colours that read well on parchment; assigned in order to selected calendars.
INKS = ["#7a2a1f", "#2f5a3a", "#2b4570", "#8a5a14", "#5b2f5e", "#3f6b6b", "#6b3a20", "#4a4a2a"]


@dataclass
class Calendar:
    provider: str          # icloud | google
    id: str                # provider's calendar id / URL
    name: str              # name as the provider shows it
    label: str = ""        # shorter name for the panel (defaults to name)
    ink: str = INKS[0]
    show: bool = True

    def to_public(self) -> dict[str, Any]:
        return {"key": self.key, "label": (self.label or self.name).strip(), "ink": self.ink, "provider": self.provider}

    @property
    def key(self) -> str:
        return f"{self.provider}:{hashlib.sha1(self.id.encode()).hexdigest()[:10]}"


@dataclass
class Event:
    cal: str               # Calendar.key
    title: str
    start: str             # ISO date (all-day) or ISO datetime with offset
    end: str
    all_day: bool
    location: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_selection() -> list[Calendar]:
    try:
        data = json.loads(SELECTION_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return []
    return [Calendar(**c) for c in data.get("calendars", [])]


def save_selection(cals: list[Calendar]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SELECTION_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"calendars": [asdict(c) for c in cals]}, indent=2), encoding="utf-8")
    tmp.replace(SELECTION_FILE)


def write_private(path: Path, text: str) -> None:
    """Write a token file only the panel user can read."""
    AUTH_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(AUTH_DIR, 0o700)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    tmp.replace(path)


def window(tz: ZoneInfo, days: int, start_day: date | None = None) -> tuple[datetime, datetime]:
    """Local midnight today (or start_day) through midnight `days` later."""
    d0 = start_day or datetime.now(tz).date()
    start = datetime.combine(d0, time.min, tzinfo=tz)
    return start, start + timedelta(days=days)
