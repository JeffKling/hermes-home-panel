"""Google Calendar via the REST API with an OAuth desktop client (loopback + PKCE).

Secrets (secrets.env): GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET.
Refresh token: /var/lib/hermes-panel/auth/google.json (panel only, 600).
Scopes cover Phase 4 too (create events, Google Tasks) so there is one consent.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
from datetime import datetime
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import httpx

from .common import AUTH_DIR, Calendar, Event, write_private

TOKEN_FILE = AUTH_DIR / "google.json"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/calendar/v3"
SCOPES = [
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/tasks",
    "openid",
    "email",
]

_access: dict[str, float | str] = {"token": "", "exp": 0.0}


def _client_creds() -> tuple[str, str]:
    cid = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
    sec = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
    if not cid or not sec:
        raise RuntimeError("Google not set up: run  sudo panel-cal secret google")
    return cid, sec


def configured() -> bool:
    return TOKEN_FILE.exists()


# ---- One-time sign-in (used by panel-cal) ----------------------------------------
def start_auth(redirect_uri: str) -> tuple[str, str, str]:
    """Return (url to open, PKCE verifier, state)."""
    cid, _ = _client_creds()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    q = {
        "client_id": cid,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",          # always return a refresh token
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(q, quote_via=quote)}", verifier, state


def finish_auth(code: str, verifier: str, redirect_uri: str) -> str:
    """Swap the code for tokens, save the refresh token, return the account email."""
    cid, sec = _client_creds()
    r = httpx.post(TOKEN_URL, data={
        "code": code, "client_id": cid, "client_secret": sec, "redirect_uri": redirect_uri,
        "grant_type": "authorization_code", "code_verifier": verifier,
    }, timeout=20)
    r.raise_for_status()
    tok = r.json()
    if "refresh_token" not in tok:
        raise RuntimeError("Google returned no refresh token; remove the app at myaccount.google.com/permissions and retry")
    email = ""
    if "id_token" in tok:  # payload only; it came straight from Google over TLS
        payload = tok["id_token"].split(".")[1]
        email = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))).get("email", "")
    write_private(TOKEN_FILE, json.dumps({"refresh_token": tok["refresh_token"], "scope": tok.get("scope", ""),
                                          "account": email, "saved": int(time.time())}))
    _access.update(token=tok["access_token"], exp=time.time() + int(tok.get("expires_in", 3600)) - 60)
    return email


# ---- API calls -------------------------------------------------------------------
def _token() -> str:
    if _access["token"] and time.time() < float(_access["exp"]):
        return str(_access["token"])
    try:
        saved = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RuntimeError("Google not signed in: run  sudo panel-cal auth google") from None
    cid, sec = _client_creds()
    r = httpx.post(TOKEN_URL, data={"client_id": cid, "client_secret": sec,
                                    "refresh_token": saved["refresh_token"], "grant_type": "refresh_token"}, timeout=20)
    if r.status_code == 400 and "invalid_grant" in r.text:
        raise RuntimeError("Google sign-in expired or was revoked: run  sudo panel-cal auth google")
    r.raise_for_status()
    tok = r.json()
    _access.update(token=tok["access_token"], exp=time.time() + int(tok.get("expires_in", 3600)) - 60)
    return str(_access["token"])


def _get(path: str, params: dict | None = None) -> dict:
    r = httpx.get(f"{API}{path}", params=params, headers={"Authorization": f"Bearer {_token()}"}, timeout=20)
    r.raise_for_status()
    return r.json()


def account() -> str:
    try:
        return json.loads(TOKEN_FILE.read_text(encoding="utf-8")).get("account", "")
    except FileNotFoundError:
        return ""


def list_calendars() -> list[Calendar]:
    out, page = [], None
    while True:
        data = _get("/users/me/calendarList", {"pageToken": page} if page else None)
        for c in data.get("items", []):
            out.append(Calendar(provider="google", id=c["id"], name=(c.get("summaryOverride") or c.get("summary", c["id"])).strip()))
        page = data.get("nextPageToken")
        if not page:
            return out


def events(cals: list[Calendar], start: datetime, end: datetime, tz: ZoneInfo) -> list[Event]:
    out: list[Event] = []
    for cal in cals:
        page = None
        while True:
            params = {"timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true",
                      "orderBy": "startTime", "maxResults": 250, "timeZone": str(tz)}
            if page:
                params["pageToken"] = page
            data = _get(f"/calendars/{quote(cal.id, safe='')}/events", params)
            for e in data.get("items", []):
                if e.get("status") == "cancelled":
                    continue
                s, en = e.get("start", {}), e.get("end", {})
                all_day = "date" in s
                st = s.get("date") or _local(s.get("dateTime"), tz)
                et = en.get("date") or _local(en.get("dateTime"), tz) or st
                out.append(Event(cal=cal.key, title=e.get("summary", "(no title)"), start=st, end=et,
                                 all_day=all_day, location=e.get("location", "")))
            page = data.get("nextPageToken")
            if not page:
                break
    return out


def _local(iso: str | None, tz: ZoneInfo) -> str:
    if not iso:
        return ""
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(tz).isoformat()
