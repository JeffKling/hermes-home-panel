#!/usr/bin/env bash
# Replace the Raspberry Pi boot visuals with the parchment Hermes screen.
# Run with sudo:  sudo bash /home/hermes/hermes-home-panel/scripts/install-boot-splash.sh
#   1. firmware rainbow square  -> off            (config.txt disable_splash=1)
#   2. kernel text / raspberries / blinking cursor -> hidden (cmdline.txt)
#   3. Pi logo splash (plymouth "pix") -> parchment + Hermes logo (theme hermes-panel)
#   4. swaybg installed so the labwc session shows parchment, not the desktop, until Chromium opens
# Undo: sudo plymouth-set-default-theme -R pix ; restore /boot/firmware/cmdline.txt.bak-hermes ;
#       remove disable_splash=1 from config.txt
clear

SCRIPT_NAME="install-boot-splash"
START_TIME=$(date +%s)
START_DISPLAY=$(date '+%Y-%m-%d %H:%M:%S')
CYAN='\e[36m'; GREEN='\e[32m'; YELLOW='\e[33m'; RED='\e[31m'; RESET='\e[0m'

echo -e "${CYAN}$(printf '=%.0s' {1..60})${RESET}"
echo -e "${CYAN}  START   : ${SCRIPT_NAME}${RESET}"
echo -e "${CYAN}  STARTED : ${START_DISPLAY}${RESET}"
echo -e "${CYAN}$(printf '=%.0s' {1..60})${RESET}"

[ "$(id -u)" -eq 0 ] || { echo -e "${RED}FATAL: run with sudo${RESET}"; exit 1; }

REPO="$(cd "$(dirname "$0")/.." && pwd)"
BOOT=/boot/firmware
CONFIG="$BOOT/config.txt"
CMDLINE="$BOOT/cmdline.txt"
THEME_DIR=/usr/share/plymouth/themes/hermes-panel

[ -f "$CONFIG" ] && [ -f "$CMDLINE" ] || { echo -e "${RED}FATAL: $BOOT not found${RESET}"; exit 1; }

# --- 1. Firmware rainbow square ------------------------------------------------
if grep -q '^disable_splash=1' "$CONFIG"; then
  echo -e "${CYAN}config.txt: disable_splash already set${RESET}"
else
  printf '\n[all]\n# hermes-panel: no rainbow square at power-on\ndisable_splash=1\n' >> "$CONFIG"
  echo -e "${GREEN}OK: config.txt disable_splash=1${RESET}"
fi

# --- 2. Kernel command line (single line; backed up once) ----------------------
[ -f "$CMDLINE.bak-hermes" ] || cp -p "$CMDLINE" "$CMDLINE.bak-hermes"
LINE=$(tr -d '\n' < "$CMDLINE")
BEFORE="$LINE"
LINE=$(echo "$LINE" | sed -E 's/(^| )console=tty1( |$)/\1console=tty3\2/')   # boot text to a hidden console
for tok in quiet splash plymouth.ignore-serial-consoles logo.nologo vt.global_cursor_default=0; do
  echo " $LINE " | grep -q " $tok " || LINE="$LINE $tok"
done
if [ "$LINE" = "$BEFORE" ]; then
  echo -e "${CYAN}cmdline.txt: already set${RESET}"
else
  echo "$LINE" > "$CMDLINE"
  echo -e "${GREEN}OK: cmdline.txt updated (backup: cmdline.txt.bak-hermes)${RESET}"
  echo "  before: $BEFORE"
  echo "  after : $LINE"
fi

# --- 3. Plymouth theme ----------------------------------------------------------
echo -e "${CYAN}-- Packages (plymouth, swaybg) --${RESET}"
apt-get install -y -q plymouth plymouth-themes swaybg >/dev/null \
  && echo -e "${GREEN}OK: packages present${RESET}" \
  || echo -e "${YELLOW}WARNING: apt install had problems - check above${RESET}"

install -d -m 755 "$THEME_DIR"
install -m 644 "$REPO/boot/plymouth/hermes-panel.plymouth" "$THEME_DIR/"
install -m 644 "$REPO/boot/plymouth/hermes-panel.script"   "$THEME_DIR/"
install -m 644 "$REPO/app/static/boot/logo.png"            "$THEME_DIR/logo.png"
echo -e "${CYAN}Setting theme and rebuilding initramfs (about a minute)...${RESET}"
if plymouth-set-default-theme -R hermes-panel >/tmp/plymouth-theme.log 2>&1; then
  echo -e "${GREEN}OK: boot theme is $(plymouth-set-default-theme)${RESET}"
else
  echo -e "${YELLOW}WARNING: theme change failed - see /tmp/plymouth-theme.log${RESET}"
fi

echo -e "${CYAN}Next: bash /opt/hermes-panel/bin/install-kiosk.sh (as screen) adds the parchment backdrop, then reboot.${RESET}"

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
