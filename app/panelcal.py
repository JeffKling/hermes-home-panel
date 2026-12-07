"""panel-cal: one-time calendar setup, run through the `panel-cal` wrapper (sudo).

  panel-cal status          what is set up, which calendars are shown
  panel-cal auth google     sign in to Google (opens a link through an SSH tunnel)
  panel-cal pick            choose which calendars the panel shows
  panel-cal show [days]     print upcoming events, as the panel sees them
"""

from __future__ import annotations

import os
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import yaml

from app.cal import google, icloud, service
from app.cal.common import INKS, Calendar, load_selection, save_selection

C, G, Y, R, X = "\033[36m", "\033[32m", "\033[33m", "\033[31m", "\033[0m"
PORT = 8765
REDIRECT = f"http://127.0.0.1:{PORT}/"


def tz() -> ZoneInfo:
    cfg_path = Path(os.environ.get("PANEL_CONFIG", "/etc/hermes-panel/panel.yaml"))
    try:
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        cfg = {}
    return ZoneInfo(cfg.get("panel", {}).get("timezone", "America/New_York"))


def status() -> None:
    print(f"{C}-- Sources --{X}")
    print(f"iCloud : {'credentials saved' if icloud.configured() else Y + 'not set up (sudo panel-cal secret icloud)' + X}")
    if google.configured():
        print(f"Google : signed in as {google.account() or '(unknown)'}")
    elif os.environ.get("GOOGLE_OAUTH_CLIENT_ID"):
        print(f"Google : {Y}client saved, not signed in (sudo panel-cal auth google){X}")
    else:
        print(f"Google : {Y}not set up (sudo panel-cal secret google){X}")
    print(f"Photos : {'share link saved' if os.environ.get('PHOTOS_SHARE_URL') else Y + 'not set up (sudo panel-cal secret photos)' + X}")
    print(f"Settings PIN : {'set' if os.environ.get('PANEL_ADMIN_PIN') else Y + 'not set (sudo panel-cal secret pin)' + X}")
    print(f"{C}-- Shown on the panel --{X}")
    sel = load_selection()
    if not sel:
        print(f"{Y}none yet (sudo panel-cal pick){X}")
    for c in sel:
        print(f"  [{'x' if c.show else ' '}] {c.provider:6} {(c.label or c.name).strip()}")


def auth_google() -> None:
    url, verifier, state = google.start_auth(REDIRECT)
    result: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - http.server API
            q = parse_qs(urlparse(self.path).query)
            if "code" not in q and "error" not in q:
                self.send_response(404); self.end_headers(); return
            result.update({k: v[0] for k, v in q.items()})
            ok = "code" in q and q.get("state", [""])[0] == state
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "Signed in. You can close this tab and go back to the terminal." if ok else "Sign-in failed. Check the terminal."
            self.wfile.write(f"<p style='font:20px Georgia;margin:3em'>{msg}</p>".encode())
            threading.Thread(target=self.server.shutdown, daemon=True).start()

        def log_message(self, *a):  # keep the terminal clean
            pass

    srv = HTTPServer(("127.0.0.1", PORT), Handler)
    print(f"{C}1. On Home-PC, open a NEW terminal and keep it open:{X}")
    print(f"     ssh -N -L {PORT}:127.0.0.1:{PORT} screen@192.168.10.135")
    print(f"{C}2. Open this link in the browser where you're signed in as jklingelhoefer@gmail.com:{X}")
    print(f"\n{url}\n")
    print(f"{C}Waiting for Google (Ctrl+C to cancel)...{X}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print(f"{Y}cancelled{X}"); sys.exit(1)
    if result.get("state") != state or "code" not in result:
        print(f"{R}Google sign-in failed: {result.get('error', 'state mismatch')}{X}"); sys.exit(1)
    email = google.finish_auth(result["code"], verifier, REDIRECT)
    print(f"{G}OK: Google signed in as {email or '(email not returned)'}. You can close the ssh tunnel.{X}")


def pick() -> None:
    found: list[Calendar] = []
    for name, mod, ready in (("iCloud", icloud, icloud.configured()), ("Google", google, google.configured())):
        if not ready:
            print(f"{Y}{name}: not set up, skipped{X}")
            continue
        try:
            got = mod.list_calendars()
            print(f"{G}{name}: {len(got)} calendars{X}")
            found.extend(got)
        except Exception as exc:  # noqa: BLE001
            print(f"{R}{name}: {exc}{X}")
    if not found:
        print(f"{R}No calendars found - set up a source first (panel-cal status){X}"); sys.exit(1)

    current = {(c.provider, c.id): c for c in load_selection()}
    for i, c in enumerate(found, 1):
        mark = "x" if current.get((c.provider, c.id), Calendar("", "", "", show=False)).show else " "
        print(f"  {i:2}. [{mark}] {c.provider:6} {c.name}")
    ans = input(f"{C}Numbers to show on the panel, space-separated (Enter keeps the [x] ones): {X}").split()
    if ans:
        chosen = {int(a) for a in ans if a.isdigit() and 1 <= int(a) <= len(found)}
    else:
        chosen = {i for i, c in enumerate(found, 1) if (c.provider, c.id) in current and current[(c.provider, c.id)].show}

    picked: list[Calendar] = []
    used = {c.ink for c in current.values()}
    spare = [i for i in INKS if i not in used] + INKS
    for i, c in enumerate(found, 1):
        if i not in chosen:
            continue
        old = current.get((c.provider, c.id))
        label = input(f"  Short label for '{c.name}' (Enter = {old.label if old and old.label else c.name}): ").strip()
        c.label = (label or (old.label if old else "") or c.name).strip()
        c.ink = old.ink if old else spare.pop(0)
        picked.append(c)
    save_selection(picked)
    service.clear_cache()
    print(f"{G}OK: {len(picked)} calendar(s) will show on the panel{X}")


def show(days: int) -> None:
    z = tz()
    data = service.get_events(z, days)
    labels = {c["key"]: c["label"] for c in data["calendars"]}
    for p, e in data["errors"].items():
        print(f"{R}{p}: {e}{X}")
    day = ""
    for e in data["events"]:
        d = e["start"][:10]
        if d != day:
            day = d
            print(f"{C}{datetime.fromisoformat(d).strftime('%A %b %d')}{X}")
        when = "all day" if e["all_day"] else datetime.fromisoformat(e["start"]).strftime("%I:%M %p").lstrip("0")
        print(f"  {when:>9}  {e['title']}  {Y}[{labels.get(e['cal'], '?')}]{X}")
    if not data["events"]:
        print(f"{Y}no events in the next {days} days{X}")


def main(argv: list[str]) -> None:
    cmd = argv[0] if argv else "status"
    if cmd == "status":
        status()
    elif cmd == "auth" and argv[1:2] == ["google"]:
        auth_google()
    elif cmd == "pick":
        pick()
    elif cmd == "show":
        show(int(argv[1]) if len(argv) > 1 else 7)
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
