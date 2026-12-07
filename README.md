# Hermes Home Panel

From-scratch wall/desk panel running [Hermes Agent](https://hermes-agent.nousresearch.com/) on a Raspberry Pi, with a touch dashboard, voice, calendars, and optional chores/rewards.

One repeatable image, one config file per panel. This repo holds the per-panel config and the setup scripts. It never holds secrets.

## Layout

| Path | What lives there |
|---|---|
| `panels/` | One YAML file per panel (`panel-1-thescreen.yaml`, ...). Copy `panel.example.yaml` for a new panel. |
| `secrets.example.env` | Names of every secret a panel needs. Real values live only on the device. |
| `app/` | Hub web app (FastAPI + plain HTML/JS). Runs as `panel` on 127.0.0.1:8080. |
| `scripts/` | Setup and maintenance scripts for the Pi (Bash). `install-panel.sh` (sudo), `install-kiosk.sh` (as screen). |
| `docs/` | Design notes and runbooks. |

## Panels

| Panel | Host | Location | Notes |
|---|---|---|---|
| 1 | `TheScreen` (Pi 5 8GB) | Jeff's home | Chores module off |
| 2 | TBD (Pi 4) | Jeff's sister's home | Chores + rewards on, parent approval |

## Rules

- **No secrets in git.** API keys, OAuth tokens, ICS URLs, and Pangolin/Newt credentials stay on the device:
  - Hermes keys: `/home/hermes/.hermes/.env` (owned by `hermes`, mode 600)
  - Newt: `/etc/newt/newt.env` (root, 600)
  - Panel secrets: `/etc/hermes-panel/secrets.env` (root:hermes, 640)
- **Panels pull, they never push.** Each Pi has its own read-only deploy key. Edits come from Jeff's workstation.
- **Each panel is isolated.** Separate Hermes profile, separate Claude Console workspace with its own spend cap, no shared memory or credentials.
- Project state and decisions: `STATE.md` in Jeff's Nextcloud (`AI/Bob/Personal/hermes-home-panel`).
