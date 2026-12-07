#!/usr/bin/env bash
# Install or update the Hermes Home Panel hub web app on this Pi.
# Run from the screen account:  sudo bash /home/hermes/hermes-home-panel/scripts/install-panel.sh
# Safe to re-run: it updates code, deps, config and the service in place.
clear

SCRIPT_NAME="install-panel"
START_TIME=$(date +%s)
START_DISPLAY=$(date '+%Y-%m-%d %H:%M:%S')
CYAN='\e[36m'; GREEN='\e[32m'; YELLOW='\e[33m'; RED='\e[31m'; RESET='\e[0m'

echo -e "${CYAN}$(printf '=%.0s' {1..60})${RESET}"
echo -e "${CYAN}  START   : ${SCRIPT_NAME}${RESET}"
echo -e "${CYAN}  STARTED : ${START_DISPLAY}${RESET}"
echo -e "${CYAN}$(printf '=%.0s' {1..60})${RESET}"

[ "$(id -u)" -eq 0 ] || { echo -e "${RED}FATAL: run with sudo${RESET}"; exit 1; }

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_ROOT=/opt/hermes-panel
ETC_DIR=/etc/hermes-panel
STATE_DIR=/var/lib/hermes-panel
PHOTO_DIR=$STATE_DIR/photos
KIOSK_USER=screen
HOST_LC=$(hostname | tr '[:upper:]' '[:lower:]')

# --- Which panel config belongs to this host ---------------------------------
PANEL_YAML=$(ls "$REPO_DIR"/panels/panel-*-"$HOST_LC".yaml 2>/dev/null | head -1)
[ -n "$PANEL_YAML" ] || { echo -e "${RED}FATAL: no panels/panel-*-${HOST_LC}.yaml in repo${RESET}"; exit 1; }
echo -e "${CYAN}repo   : ${REPO_DIR} ($(git -c safe.directory="$REPO_DIR" -C "$REPO_DIR" log --oneline -1 2>/dev/null))${RESET}"
echo -e "${CYAN}config : ${PANEL_YAML}${RESET}"

# --- Packages ------------------------------------------------------------------
apt-get install -y -qq python3-venv rsync curl fonts-noto-color-emoji fonts-ebgaramond >/dev/null \
  && echo -e "${GREEN}OK: python3-venv, rsync, curl, fonts present${RESET}" \
  || echo -e "${YELLOW}WARNING: apt install had errors${RESET}"

# --- Service user: no login, no home dir contents, no sudo ----------------------
if id panel >/dev/null 2>&1; then
  echo -e "${CYAN}user panel exists${RESET}"
else
  useradd --system --home-dir "$STATE_DIR" --shell /usr/sbin/nologin --comment "Hermes Home Panel web app" panel \
    && echo -e "${GREEN}OK: system user panel created${RESET}"
fi

# --- Code: root-owned, read-only to the service ------------------------------------
install -d -m 755 "$APP_ROOT"
rsync -a --delete --exclude '__pycache__' "$REPO_DIR/app/" "$APP_ROOT/app/"
git -c safe.directory="$REPO_DIR" -C "$REPO_DIR" log -1 --format="%h %cd" --date=format:"%Y-%m-%d %H:%M" > "$APP_ROOT/app/VERSION" 2>/dev/null || true
chown -R root:root "$APP_ROOT/app"; chmod -R go-w "$APP_ROOT/app"
install -d -m 755 "$APP_ROOT/bin"
install -m 755 "$REPO_DIR/scripts/install-kiosk.sh" "$APP_ROOT/bin/install-kiosk.sh"   # screen can't read /home/hermes
install -m 755 "$REPO_DIR/scripts/panel-screen" "$APP_ROOT/bin/panel-screen"                # overnight blanking (kiosk session)
install -m 755 "$REPO_DIR/scripts/panel-update" "$APP_ROOT/bin/panel-update"                # scheduled updates + rollback
install -m 755 "$REPO_DIR/scripts/panel-cal" /usr/local/bin/panel-cal                # calendar setup (sudo panel-cal)
echo -e "${GREEN}OK: app synced to ${APP_ROOT}/app, kiosk installer at ${APP_ROOT}/bin${RESET}"

# --- Python env ---------------------------------------------------------------------
[ -x "$APP_ROOT/venv/bin/python" ] || python3 -m venv "$APP_ROOT/venv"
"$APP_ROOT/venv/bin/pip" install -q --upgrade pip >/dev/null 2>&1
"$APP_ROOT/venv/bin/pip" install -q -r "$APP_ROOT/app/requirements.txt" \
  && echo -e "${GREEN}OK: python deps installed${RESET}" \
  || { echo -e "${RED}FATAL: pip install failed${RESET}"; exit 1; }

# --- Config + secrets: readable by panel only ----------------------------------------
install -d -m 750 -o root -g panel "$ETC_DIR"
install -m 640 -o root -g panel "$PANEL_YAML" "$ETC_DIR/panel.yaml"
if [ ! -f "$ETC_DIR/secrets.env" ]; then
  install -m 640 -o root -g panel /dev/null "$ETC_DIR/secrets.env"
  echo -e "${GREEN}OK: empty ${ETC_DIR}/secrets.env created (filled in Phase 2)${RESET}"
fi

# --- State + photos: the kiosk user can drop photos in, panel can read them ------------
install -d -m 755 -o panel -g panel "$STATE_DIR"
install -d -m 700 -o panel -g panel "$STATE_DIR/auth"                               # OAuth tokens
install -d -m 2755 -o "$KIOSK_USER" -g panel "$PHOTO_DIR"
install -d -m 755 -o panel -g panel "$PHOTO_DIR/nextcloud"                       # synced from Nextcloud by the photos timer

# --- systemd service: localhost only, sandboxed ----------------------------------------
cat > /etc/systemd/system/hermes-panel.service <<'EOF'
[Unit]
Description=Hermes Home Panel web app
After=network-online.target
Wants=network-online.target

[Service]
User=panel
Group=panel
Environment=PANEL_CONFIG=/etc/hermes-panel/panel.yaml
Environment=PANEL_PHOTOS=/var/lib/hermes-panel/photos
EnvironmentFile=-/etc/hermes-panel/secrets.env
WorkingDirectory=/opt/hermes-panel
ExecStart=/opt/hermes-panel/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8080 --no-server-header
Restart=always
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=/var/lib/hermes-panel
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes

[Install]
WantedBy=multi-user.target
EOF

# --- Photo sync from a Nextcloud share: hourly, as panel, sandboxed --------------------
cat > /etc/systemd/system/hermes-panel-photos.service <<'UNIT'
[Unit]
Description=Hermes Home Panel - sync photos from Nextcloud share
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=panel
Group=panel
Environment=PANEL_PHOTOS=/var/lib/hermes-panel/photos
EnvironmentFile=-/etc/hermes-panel/secrets.env
WorkingDirectory=/opt/hermes-panel
ExecStart=/opt/hermes-panel/venv/bin/python -m app.photosync
Nice=10
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=/var/lib/hermes-panel/photos/nextcloud
UNIT
cat > /etc/systemd/system/hermes-panel-photos.timer <<'UNIT'
[Unit]
Description=Hourly photo sync for the Hermes Home Panel

[Timer]
OnBootSec=3min
OnUnitActiveSec=1h
RandomizedDelaySec=5min

[Install]
WantedBy=timers.target
UNIT

# --- Updates: root checks every 5 min whether one is due (schedule set in Settings) -------
cat > /etc/systemd/system/hermes-panel-update.service <<'UNIT'
[Unit]
Description=Hermes Home Panel - pull repo, reinstall, roll back on failure
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/opt/hermes-panel/bin/panel-update
TimeoutStartSec=15min
UNIT
cat > /etc/systemd/system/hermes-panel-update.timer <<'UNIT'
[Unit]
Description=Check whether a panel update is due

[Timer]
OnBootSec=5min
OnCalendar=*:0/5

[Install]
WantedBy=timers.target
UNIT
cat > /etc/systemd/system/hermes-panel-update.path <<'UNIT'
[Unit]
Description=Run a panel update when Settings asks for one

[Path]
PathExists=/var/lib/hermes-panel/update-request

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable hermes-panel >/dev/null 2>&1
systemctl enable --now hermes-panel-update.timer hermes-panel-update.path >/dev/null 2>&1 && echo -e "${GREEN}OK: update timer + Check-now trigger on${RESET}"
systemctl enable --now hermes-panel-photos.timer >/dev/null 2>&1 && echo -e "${GREEN}OK: hourly photo sync timer on${RESET}"
systemctl restart hermes-panel && echo -e "${GREEN}OK: hermes-panel (re)started${RESET}"

# --- Verify ----------------------------------------------------------------------
echo -e "${CYAN}-- Verify --${RESET}"
for i in $(seq 1 20); do curl -fs http://127.0.0.1:8080/api/health >/dev/null && break; sleep 1; done
systemctl is-active hermes-panel
curl -fs http://127.0.0.1:8080/api/health && echo
curl -fs -o /dev/null -w "weather HTTP %{http_code}\n" http://127.0.0.1:8080/api/weather \
  || echo -e "${YELLOW}WARNING: weather not reachable yet (check internet / Open-Meteo)${RESET}"
ss -ltnp | grep ':8080' | grep -q '127.0.0.1' && echo -e "${GREEN}listening on 127.0.0.1:8080 only${RESET}" \
  || echo -e "${YELLOW}WARNING: check listen address${RESET}"
ls -ld "$ETC_DIR" "$ETC_DIR"/* "$PHOTO_DIR"

END_TIME=$(date +%s)
END_DISPLAY=$(date '+%Y-%m-%d %H:%M:%S')
ELAPSED=$((END_TIME - START_TIME))
MM=$(printf "%02d" $((ELAPSED / 60)))
SS=$(printf "%02d" $((ELAPSED % 60)))

echo -e "${CYAN}$(printf '=%.0s' {1..60})${RESET}"
echo -e "${CYAN}  END     : ${SCRIPT_NAME}${RESET}"
echo -e "${CYAN}  ENDED   : ${END_DISPLAY}${RESET}"
echo -e "${CYAN}  ELAPSED : ${MM}:${SS}${RESET}"
echo -e "${CYAN}$(printf '=%.0s' {1..60})${RESET}"
