#!/usr/bin/env bash
# Make the desktop session open the panel full-screen at login.
# Run as screen (no sudo):  bash /opt/hermes-panel/bin/install-kiosk.sh   (copied there by install-panel.sh)
# Undo:                     bash /opt/hermes-panel/bin/install-kiosk.sh --remove
# Escape a running kiosk:   Alt+F4 (keyboard), or ssh in and: pkill -f 'chromium.*127.0.0.1:8080'
clear

SCRIPT_NAME="install-kiosk"
START_TIME=$(date +%s)
START_DISPLAY=$(date '+%Y-%m-%d %H:%M:%S')
CYAN='\e[36m'; GREEN='\e[32m'; YELLOW='\e[33m'; RED='\e[31m'; RESET='\e[0m'

echo -e "${CYAN}$(printf '=%.0s' {1..60})${RESET}"
echo -e "${CYAN}  START   : ${SCRIPT_NAME}${RESET}"
echo -e "${CYAN}  STARTED : ${START_DISPLAY}${RESET}"
echo -e "${CYAN}$(printf '=%.0s' {1..60})${RESET}"

[ "$(whoami)" = "screen" ] || { echo -e "${RED}FATAL: run as screen, not $(whoami)${RESET}"; exit 1; }

LAUNCHER="$HOME/.local/bin/panel-kiosk"
AUTOSTART_DIR="$HOME/.config/labwc"
AUTOSTART="$AUTOSTART_DIR/autostart"
MARK="# hermes-panel kiosk"

if [ "$1" = "--remove" ]; then
  [ -f "$AUTOSTART" ] && sed -i "/$MARK/d" "$AUTOSTART"
  rm -f "$LAUNCHER"
  echo -e "${GREEN}Kiosk autostart removed. Takes effect next login.${RESET}"
  exit 0
fi

command -v chromium >/dev/null || { echo -e "${RED}FATAL: chromium not installed${RESET}"; exit 1; }
curl -fs http://127.0.0.1:8080/api/health >/dev/null \
  || echo -e "${YELLOW}WARNING: panel service not answering yet - kiosk will wait for it${RESET}"

# Launcher: wait for the web app, then open Chromium in kiosk mode on the panel
install -d "$HOME/.local/bin"
cat > "$LAUNCHER" <<'EOF'
#!/usr/bin/env bash
for i in $(seq 1 60); do curl -fs http://127.0.0.1:8080/api/health >/dev/null && break; sleep 2; done
exec chromium \
  --kiosk --app=http://127.0.0.1:8080 \
  --ozone-platform=wayland \
  --noerrdialogs --disable-infobars --no-first-run \
  --disable-session-crashed-bubble --disable-features=Translate \
  --password-store=basic \
  --overscroll-history-navigation=0 --disable-pinch \
  --user-data-dir="$HOME/.config/panel-kiosk"
EOF
chmod 755 "$LAUNCHER"
echo -e "${GREEN}OK: launcher at ${LAUNCHER}${RESET}"

# Autostart entries for the labwc (Wayland) session, rewritten each run:
#   backdrop - parchment + Hermes logo straight away, so the desktop never shows
#   kiosk    - Chromium once the web app answers
install -d "$AUTOSTART_DIR"
touch "$AUTOSTART"
sed -i "/$MARK/d" "$AUTOSTART"
LOGO=/opt/hermes-panel/app/static/boot/logo.png
if command -v swaybg >/dev/null && [ -f "$LOGO" ]; then
  echo "swaybg -c '#efe2c4' -i $LOGO -m center & $MARK" >> "$AUTOSTART"
  echo -e "${GREEN}OK: parchment backdrop added${RESET}"
else
  echo -e "${YELLOW}WARNING: swaybg or logo missing - run install-boot-splash.sh first for the backdrop${RESET}"
fi
echo "$LAUNCHER & $MARK" >> "$AUTOSTART"
echo -e "${GREEN}OK: kiosk entry in ${AUTOSTART}${RESET}"

echo -e "${CYAN}-- Check --${RESET}"
echo "session type: ${XDG_SESSION_TYPE:-unknown (normal over SSH)}"
grep -n "$MARK" "$AUTOSTART"
echo -e "${CYAN}Start it now without logging out: run 'panel-kiosk &' from a terminal on the Pi's own screen,${RESET}"
echo -e "${CYAN}or reboot. Alt+F4 exits the kiosk.${RESET}"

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
