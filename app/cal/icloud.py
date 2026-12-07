"""iCloud calendars over CalDAV with an app-specific password.

Secrets (in /etc/hermes-panel/secrets.env): ICLOUD_CALDAV_USER, ICLOUD_CALDAV_APP_PASSWORD.
Read-only use today; the same login allows creating events in Phase 4.
"""

from __future__ import annotations

import json
import os
import time
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .common import AUTH_DIR, Calendar, Event, write_private

URL = "https://caldav.icloud.com"


LOGIN_FILE = AUTH_DIR / "icloud.json"   # written when signing in from the Settings book


def _creds() -> tuple[str, str]:
    """Sign-in from the Settings book wins; otherwise the one saved with panel-cal."""
    try:
        d = json.loads(LOGIN_FILE.read_text(encoding="utf-8"))
        if d.get("user") and d.get("password"):
            return d["user"], d["password"]
    except (FileNotFoundError, ValueError):
        pass
    return os.environ.get("ICLOUD_CALDAV_USER", ""), os.environ.get("ICLOUD_CALDAV_APP_PASSWORD", "")


def _client(url: str = URL, user: str | None = None, pw: str | None = None):
    """iCloud puts each account on its own host (pNN-caldav.icloud.com), so calendar
    requests must use a client for that host, not the caldav.icloud.com entry point."""
    import caldav  # imported lazily so the app starts even if the package is missing

    if user is None:
        user, pw = _creds()
    if not user or not pw:
        raise RuntimeError("iCloud not set up: sign in from Settings, or sudo panel-cal secret icloud")
    return caldav.DAVClient(url=url, username=user, password=pw, timeout=20)


def configured() -> bool:
    u, p = _creds()
    return bool(u and p)


def user() -> str:
    return _creds()[0]


def test_login(user: str, pw: str) -> int:
    """Log in with these details; returns how many calendars the account has."""
    with _client(URL, user, pw) as client:
        return len(client.principal().calendars())


def save_login(user: str, pw: str) -> None:
    write_private(LOGIN_FILE, json.dumps({"user": user, "password": pw, "saved": int(time.time())}))


def list_calendars() -> list[Calendar]:
    with _client() as client:
        principal = client.principal()
        out = []
        for c in principal.calendars():
            comps = []
            try:
                comps = c.get_supported_components()
            except Exception:  # noqa: BLE001 - some servers don't answer; assume events
                comps = ["VEVENT"]
            if "VEVENT" not in comps:
                continue  # skip reminders-only lists
            out.append(Calendar(provider="icloud", id=str(c.url), name=(c.name or "iCloud").strip()))
        return out


def _as_local(v, tz: ZoneInfo):
    """icalendar value -> (date or aware datetime) in panel time."""
    if isinstance(v, datetime):
        return v.replace(tzinfo=tz) if v.tzinfo is None else v.astimezone(tz)
    return v  # date


def vevent_to_event(comp, cal_key: str, tz: ZoneInfo) -> Event | None:
    if comp.get("STATUS", "").upper() == "CANCELLED" or "DTSTART" not in comp:
        return None
    start = _as_local(comp.decoded("DTSTART"), tz)
    if "DTEND" in comp:
        end = _as_local(comp.decoded("DTEND"), tz)
    elif "DURATION" in comp:
        end = start + comp.decoded("DURATION")
    else:
        end = start + (timedelta(days=1) if not isinstance(start, datetime) else timedelta(0))
    all_day = not isinstance(start, datetime)
    return Event(
        cal=cal_key,
        title=str(comp.get("SUMMARY", "(no title)")),
        start=start.isoformat(),
        end=end.isoformat() if isinstance(end, (date, datetime)) else start.isoformat(),
        all_day=all_day,
        location=str(comp.get("LOCATION", "") or ""),
    )


def events(cals: list[Calendar], start: datetime, end: datetime, tz: ZoneInfo) -> list[Event]:
    if not cals:
        return []
    out: list[Event] = []
    by_host: dict[str, list[Calendar]] = {}
    for cal in cals:
        u = urlsplit(cal.id)
        by_host.setdefault(f"{u.scheme}://{u.netloc}", []).append(cal)
    for host, group in by_host.items():
        with _client(host) as client:
            for cal in group:
                remote = client.calendar(url=cal.id)
                seen: set[tuple] = set()
                for obj in remote.search(start=start, end=end, event=True, expand=True):
                    for comp in obj.icalendar_instance.walk("VEVENT"):
                        ev = vevent_to_event(comp, cal.key, tz)
                        if not ev:
                            continue
                        # iCloud expands repeats on the server and caldav expands again,
                        # so the same occurrence can arrive twice
                        k = (ev.title, ev.start, ev.end, ev.all_day)
                        if k not in seen:
                            seen.add(k)
                            out.append(ev)
    return out
