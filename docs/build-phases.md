# Build phases

| # | Phase | Status |
|---|---|---|
| 0 | Bench: OS, `hermes` user, Hermes + Claude key, Newt to Pangolin, this config repo | Done 2026-12-07 |
| 1 | Shell: hub web app + Chromium kiosk, ambient screen, launcher stub (LAN HTTPS moved to phase 5) | In progress |
| 2 | Calendars read-only: iCloud CalDAV, Google/M365 ICS, FullCalendar | |
| 3 | Voice: XVF3800 + speaker, openWakeWord, faster-whisper, Piper, Hermes round trip | |
| 4 | Writes: Google Calendar/Tasks API, Microsoft Graph, voice event creation with confirm | |
| 5 | Clients: LAN HTTPS cert, iPad pairing, phone web app, per-person PINs | |
| 6 | Hardening: NVMe + SD fallback boot, Nextcloud backups, updates with rollback, image, wall mount, trim Hermes toolsets | |
| 7 | Panel 2: Pi 4 from same image, chores + rewards, sister's approvals, Pangolin | |
| 8 | Optional: voice satellites, homelab board, smart-home controls | |

## Phase 0 log (panel 1, TheScreen)

- Raspberry Pi OS Trixie desktop, kernel 6.18, bootloader current.
- `hermes` system user: locked password, no sudo, linger on, home 750.
- Hermes v0.23.6 in `/home/hermes/.hermes`, Claude Sonnet via `home-panel-1` key, reasoning low.
- Newt 1.21.0 as sandboxed systemd service; tunnel to `proxy.thingscompute.com` up.
- Config repo created (this repo); Pi cloned it to `/home/hermes/hermes-home-panel` with read-only deploy key "TheScreen (panel 1)".
