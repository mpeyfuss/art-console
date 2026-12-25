#!/usr/bin/env bash
# Set up a new console over the USB cable, then check that it worked. No Wi-Fi needed.
#
#   1. Make a card with tools/make_card.py.
#   2. Put it in the console, turn it on, and plug it into this computer.
#   3. device/new.sh
#
# For a run of them, repeat with one plugged in at a time.
set -euo pipefail
ART_CONSOLE_HOST=usb # never a console on Wi-Fi by accident
FIND_LATER=1
source "$(dirname "$0")/common.sh"
[[ $# -eq 0 ]] || { echo "Use: device/new.sh" >&2; exit 2; }

if ! answers; then
	echo "Waiting for a console over USB. First boot takes a few minutes."
	wait_for_device 900 || { echo "No console found after 15 minutes." >&2; find_device || true; exit 1; }
fi
find_device
need_device

export ART_CONSOLE_SSH_DIR="$SSH_DIR" # so deploy.sh doesn't ask for the password again
"$ROOT/device/deploy.sh" --to usb || {
	echo "Install failed. See the error above. You can run this again." >&2
	exit 1
}

echo
echo "Verifying"
hook="$(openssl md5 -r "$ROOT/device/usb/boot-custom.sh" | cut -d' ' -f1)"
remote bash -s "$hook" <<'REMOTE' || { echo "Verification failed. See above." >&2; exit 1; }
bad=0
check() { # what it is, then a command that's true if it's fine
	local what="$1"
	shift
	if "$@" >/dev/null 2>&1; then echo "  OK    $what"; else echo "  FAIL  $what"; bad=1; fi
}
menu_runs() { for _ in $(seq 15); do pgrep emulationstatio && return; sleep 2; done; return 1; }
hook_matches() { [ "$(md5sum </boot/boot-custom.sh | cut -d' ' -f1)" = "$1" ]; }
no_wifi() { ! grep -qE '^[[:space:]]*wifi[0-9]*\.(ssid|key)[[:space:]]*=[[:space:]]*[^[:space:]]' /userdata/system/batocera.conf /boot/batocera-boot.conf; }
configs=/userdata/system/configs/emulationstation

check "menu running" menu_runs
check "theme selected" grep -q 'name="ThemeSet" value="art-console"' $configs/es_settings.cfg
check "theme installed" test -s /userdata/themes/art-console/theme.xml
check "menu systems" test -s $configs/es_systems_artconsole.cfg
check "art folder" test -s /userdata/roms/art/gamelist.xml
check "owner page service enabled" bash -c 'batocera-settings-get system.services | grep -qw art_console'
check "not xcopy installed" test -s "/userdata/roms/art-games/not xcopy.pygame" -a -s /userdata/roms/art-games/not-xcopy/works.json
check "meet installed" test -s "/userdata/roms/art-meet/shake hands.pygame"
check "sleep fix" test -x $configs/scripts/suspend/art-console-wifi.sh -a -x $configs/scripts/resume/art-console-wifi.sh
check "USB access enabled at boot" hook_matches "$1"
# These would mean the card was copied from a console someone used.
check "no saved Wi-Fi networks" no_wifi
check "no Meet profile" test ! -e /userdata/saves/pygame/meet.save.json

echo
echo "Batocera $(cat /usr/share/batocera/batocera.version)"
echo "Card ID: $(cat /sys/kernel/config/usb_gadget/art-console/strings/0x409/serialnumber)"
df -h /userdata | awk 'END { print "Free space: " $4 }'
exit $bad
REMOTE
# From here, the way an owner would. The computer can take a while to ask for its address.
# The console gets it to ask once nothing is using the cable, so let go of it first.
disconnect
echo "Connecting to the owner page"
page=""
for _ in $(seq 30); do
	if curl -fs -m 3 http://10.10.10.10/api/state >/dev/null; then page=1; break; fi
	sleep 2
done
if [[ -z $page ]]; then
	echo "Could not reach the owner page at http://10.10.10.10. Reconnect the USB cable and open it in a" >&2
	echo "browser. Log on the console: /userdata/system/logs/art-console-page.log" >&2
	exit 1
fi
echo "Owner page: http://10.10.10.10 (use Safari on a Mac)"
echo "Console ready."
