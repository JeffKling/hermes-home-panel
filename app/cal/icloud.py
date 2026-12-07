"""iCloud calendars over CalDAV with an app-specific password.

Secrets (in /etc/hermes-panel/secrets.env): ICLOUD_CALDAV_USER, ICLOUD_CALDAV_APP_PASSWORD.
Read-only use today; the same login allows creating events in Phase 4.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .common import Calendar, Event

URL = "https://caldav.icloud.com"


def _client(url: str = URL):
    """iCloud puts each account on its own host (pNN-caldav.icloud.com), so calendar
    requests must use a client for that host, not the caldav.icloud.com entry point."""
    import caldav  # imported lazily so the app starts even if the package is missing

    user = os.environ.get("ICLOUD_CALDAV_USER", "")
    pw = os.environ.get("ICLOUD_CALDAV_APP_PASSWORD", "")
    if not user or not pw:
        raise RuntimeError("iCloud not set up: run  sudo panel-cal secret icloud")
    return caldav.DAVClient(url=url, username=user, password=pw, timeout=20)


def configured() -> bool:
    return bool(os.environ.get("ICLOUD_CALDAV_USER") and os.environ.get("ICLOUD_CALDAV_APP_PASSWORD"))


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
