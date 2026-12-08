# Build phases

| # | Phase | Status |
|---|---|---|
| 0 | Bench: OS, `hermes` user, Hermes + Claude key, Newt to Pangolin, this config repo | Done 2026-12-07 |
| 1 | Shell: hub web app + Chromium kiosk, ambient screen, launcher, parchment theme, boot splash, panel-only session, Nextcloud photo sync, overnight blanking 00:00-06:00 (LAN HTTPS moved to phase 5) | Done 2026-12-07 |
| 2 | Calendars read-only: iCloud CalDAV + Google API (one consent covers phase 4), agenda + book view; no M365 for now | Done 2026-12-07 |
| 3 | Voice (Hermes CLI toolsets already trimmed 2026-12-07; voice gets its own explicit list): XVF3800 + speaker, openWakeWord, faster-whisper, Piper, Hermes round trip | |
| 4 | Writes: Google Calendar/Tasks API, voice event creation with confirm | |
| 4.5 | Settings book on the panel: everything configurable by touch (see below) | v1 2026-12-07 (Google sign-in still via panel-cal) |
| 5 | Clients: LAN HTTPS cert, iPad pairing, phone web app, per-person PINs | |
| 6 | Hardening: NVMe + SD fallback boot, Nextcloud backups, updates with rollback, image, wall mount, trim Hermes toolsets | |
| 7 | Panel 2: Pi 4 from same image, chores + rewards, sister's approvals, Pangolin | |
| 8 | Optional: voice satellites, homelab board, smart-home controls | |

## Settings on the panel (Jeff: "everything should be configurable on the panel")

Goal: no SSH needed for day-to-day changes. A Settings book on the shelf, behind an admin PIN.

- Config layers: repo `panels/*.yaml` = defaults; `/var/lib/hermes-panel/settings.json` = changes
  made on the panel, which win and survive updates (install-panel.sh never touches it).
- Sections: Appearance (theme, clock, photo timing), Calendars (connect accounts, pick, labels,
  colours, agenda days), Modules (shelf books on/off), Location/weather, Screen (blanking hours,
  brightness), Voice, Network/remote access status, About/update.
- Sign-ins from the panel: iCloud app password via an on-screen keyboard; Google via a QR code
  you scan with a phone (no SSH tunnel). `panel-cal` stays as the SSH fallback.
- Secrets still never reach the browser: the page posts them once to the local service, which
  writes secrets.env / auth tokens; nothing reads them back.

## Phase 0 log (panel 1, TheScreen)

- Raspberry Pi OS Trixie desktop, kernel 6.18, bootloader current.
- `hermes` system user: locked password, no sudo, linger on, home 750.
- Hermes v0.23.6 in `/home/hermes/.hermes`, Claude Sonnet via `home-panel-1` key, reasoning low.
- Newt 1.21.0 as sandboxed systemd service; tunnel to `proxy.thingscompute.com` up.
- Config repo created (this repo); Pi cloned it to `/home/hermes/hermes-home-panel` with read-only deploy key "TheScreen (panel 1)".
