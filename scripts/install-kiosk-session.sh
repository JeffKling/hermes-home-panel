#!/usr/bin/env bash
# Log screen straight into a panel-only session: labwc with its own config, so the
# Raspberry Pi desktop (wallpaper, taskbar, file manager, notifications) never starts.
# Run with sudo:  sudo bash /home/hermes/hermes-home-panel/scripts/install-kiosk-session.sh
# Back to the normal desktop:  sudo bash .../install-kiosk-session.sh --remove   (then reboot)
# While in the kiosk session: Alt+F4 closes Chromium; use SSH for maintenance.
clear

SCRIPT_NAME="install-kiosk-session"
START_TIME=$(date +%s)
START_DISPLAY=$(date '+%Y-%m-%d %H:%M:%S')
CYAN='\e[36m'; GREEN='\e[32m'; YELLOW='\e[33m'; RED='\e[31m'; RESET='\e[0m'

echo -e "${CYAN}$(printf '=%.0s' {1..60})${RESET}"
echo -e "${CYAN}  START   : ${SCRIPT_NAME}${RESET}"
echo -e "${CYAN}  STARTED : ${START_DISPLAY}${RESET}"
echo -e "${CYAN}$(printf '=%.0s' {1..60})${RESET}"

[ "$(id -u)" -eq 0 ] || { echo -e "${RED}FATAL: run with sudo${RESET}"; exit 1; }

REPO="$(cd "$(dirname "$0")/.." && pwd)"
LIGHTDM=/etc/lightdm/lightdm.conf
SAVED=/etc/hermes-panel/previous-session
SESSION=hermes-kiosk

[ -f "$LIGHTDM" ] || { echo -e "${RED}FATAL: $LIGHTDM not found - this Pi does not use LightDM; nothing changed${RESET}"; exit 1; }
CURRENT=$(grep -E '^\s*autologin-session=' "$LIGHTDM" | tail -1 | cut -d= -f2 | tr -d ' ')
echo "current autologin-session: ${CURRENT:-<none>}"

if [ "$1" = "--remove" ]; then
  PREV=$(cat "$SAVED" 2>/dev/null)
  [ -n "$PREV" ] || { echo -e "${RED}FATAL: no saved session in $SAVED${RESET}"; exit 1; }
  sed -i -E "s/^(\s*autologin-session=).*/\1$PREV/" "$LIGHTDM"
  echo -e "${GREEN}OK: autologin-session back to $PREV - reboot to get the desktop${RESET}"
  exit 0
fi

# Screen power tools used by panel-screen (overnight blanking, wake on touch)
apt-get install -y -q swayidle wlopm >/dev/null && echo -e "${GREEN}OK: swayidle + wlopm present${RESET}" \
  || echo -e "${YELLOW}WARNING: could not install swayidle/wlopm - no overnight blanking${RESET}"

# Session files
# Must be readable by screen: /etc/hermes-panel is root:panel 750 (holds secrets), so the
# session config lives in its own world-readable folder.
install -d -m 755 /etc/hermes-kiosk /etc/hermes-kiosk/labwc
rm -rf /etc/hermes-panel/labwc   # old location from the first version
install -m 644 "$REPO/boot/labwc/autostart"       /etc/hermes-kiosk/labwc/autostart
install -m 644 "$REPO/boot/hermes-kiosk.desktop"  /usr/share/wayland-sessions/$SESSION.desktop
echo -e "${GREEN}OK: session '$SESSION' installed (config /etc/hermes-kiosk/labwc)${RESET}"

command -v swaybg >/dev/null || echo -e "${YELLOW}WARNING: swaybg missing - run install-boot-splash.sh${RESET}"
sudo -u screen test -r /etc/hermes-kiosk/labwc/autostart || echo -e "${RED}ERROR: screen cannot read the session config${RESET}"
[ -x /home/screen/.local/bin/panel-kiosk ] || echo -e "${YELLOW}WARNING: panel-kiosk missing - run install-kiosk.sh as screen${RESET}"

# Remember the desktop session once, then switch autologin to the kiosk
if [ -n "$CURRENT" ] && [ "$CURRENT" != "$SESSION" ] && [ ! -s "$SAVED" ]; then
  echo "$CURRENT" > "$SAVED"
fi
[ -f "$LIGHTDM.bak-hermes" ] || cp -p "$LIGHTDM" "$LIGHTDM.bak-hermes"
if [ -n "$CURRENT" ]; then
  sed -i -E "s/^(\s*autologin-session=).*/\1$SESSION/" "$LIGHTDM"
else
  sed -i -E "/^\[Seat:\*\]/a autologin-session=$SESSION" "$LIGHTDM"
fi
NOW=$(grep -E '^\s*autologin-session=' "$LIGHTDM" | tail -1 | cut -d= -f2 | tr -d ' ')
if [ "$NOW" = "$SESSION" ]; then
  echo -e "${GREEN}OK: autologin-session=$SESSION (desktop session saved as '$(cat "$SAVED" 2>/dev/null)')${RESET}"
else
  echo -e "${YELLOW}WARNING: could not set autologin-session - check $LIGHTDM (backup .bak-hermes)${RESET}"
fi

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
