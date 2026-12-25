#!/usr/bin/env bash
# Report what the device actually has. Read-only. Saves to build/probe.txt.
#
#   device/probe.sh
#   device/probe.sh --to AC2         a device with another name, or its address
set -euo pipefail
source "$(dirname "$0")/common.sh"
[[ $# -eq 0 ]] || { echo "Use: device/probe.sh [--to name]" >&2; exit 2; }

mkdir -p "$ROOT/build"
remote bash -s <<'REMOTE' | tee "$ROOT/build/probe.txt"
section() { printf '\n## %s\n' "$1"; }
have() { command -v "$1" >/dev/null 2>&1 && echo "$1: $(command -v "$1")" || echo "$1: missing"; }

section "Device"
tr -d '\0' </proc/device-tree/model 2>/dev/null; echo
batocera-version 2>/dev/null
uname -sr

section "Screen"
batocera-resolution currentResolution 2>/dev/null

section "Memory and storage"
free -m | sed -n 1,2p
df -h /userdata | tail -1

section "Sleep"
echo "states: $(cat /sys/power/state 2>/dev/null)"
echo "mem_sleep: $(cat /sys/power/mem_sleep 2>/dev/null)"
echo "configured: $(batocera-settings-get-master system.suspendmode 2>/dev/null)"

tail -6 /userdata/system/logs/art-console-sleep.log 2>/dev/null
tail -6 /userdata/system/logs/batocera-shutdown.log 2>/dev/null

section "USB cable"
cat /run/art-console-usb.log 2>/dev/null || echo "not set up"
for u in /sys/class/udc/*; do [ -e "$u" ] && echo "$(basename "$u"): $(cat "$u/state")"; done
for a in /sys/class/net/p2pusb*; do [ -e "$a" ] && ip addr show "$(basename "$a")"; done

section "Owner's page"
bash /userdata/system/services/art_console status 2>/dev/null || echo "not set up"
tail -5 /userdata/system/logs/art-console-page.log 2>/dev/null

section "Battery"
for b in /sys/class/power_supply/*/capacity; do [ -e "$b" ] && echo "$b: $(cat "$b")%"; done

section "Python"
python3 --version
for m in pygame ecdsa eth_keys cryptography PIL; do
	python3 -c "import $m; print('$m', getattr($m, '__version__', 'ok'))" 2>/dev/null | tail -1 | grep . || echo "$m: missing"
done

section "Tools"
for t in rsync mpv ffmpeg bluetoothctl batocera-services batocera-es-swissknife; do have "$t"; done

section "Input devices"
grep -E '^N: ' /proc/bus/input/devices

section "Bluetooth"
ls /sys/class/bluetooth 2>/dev/null | grep . || echo "no adapter"

section "Launcher"
grep -E 'name="(ThemeSet|HiddenSystems)"' /userdata/system/configs/emulationstation/es_settings.cfg 2>/dev/null
ls /userdata/themes 2>/dev/null
REMOTE
