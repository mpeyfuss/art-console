#!/usr/bin/env bash
# Debug the browser that runs HTML and SVG works.
#
#   device/browser.sh            open the test pages, save what happened, and add them as a Web row
#   device/browser.sh sound      the same, but only test sound
#   device/browser.sh remove     delete the browser from the device
#   device/browser.sh --to AC2   a device with another name, or its address
#
# Results go to build/browser/test. device/deploy.sh takes the Web row off again.
set -euo pipefail
source "$(dirname "$0")/common.sh"
source "$ROOT/device/browser/install.sh"

action="${1:-all}"
results="$ROOT/build/browser/test"
configs=/userdata/system/configs/emulationstation

case "$action" in
all | sound) need_browser ;;
remove) ;;
*) echo "Use: device/browser.sh [--to name] [sound | remove]" >&2; exit 2 ;;
esac
remote 'test -d /userdata/system' || {
	echo "Can't reach a Batocera device at $HOST. Is it awake and on Wi-Fi?" >&2
	exit 1
}

if [[ $action == remove ]]; then
	remote 'rm -rf --one-file-system /userdata/system/art-browser /userdata/roms/art-web /userdata/roms/art-live'
	remote 'rm -f /userdata/system/configs/emulationstation/es_systems_artconsole_web.cfg /userdata/system/logs/art-browser.log'
	remote batocera-es-swissknife --restart
	echo "Removed the browser and the works that need it."
	exit
fi

# No owner or permission flags, as in deploy.sh.
sync() { rsync -rt --exclude .DS_Store -e "ssh ${SSH_OPTS[*]}" "$@"; }

install_browser
echo "Copying the test pages"
stage="$SSH_DIR/pages" # common.sh deletes this folder at the end
mkdir "$stage"
for page in "$ROOT"/device/browser/test/*.html; do cp "$page" "$stage/test $(basename "$page")"; done
cp "$ROOT/device/browser/test/fps.js" "$stage/"
remote mkdir -p "$BROWSER/pages"
sync "$ROOT/device/browser/buttons.keys" "$HOST:$BROWSER/"
sync --delete "$stage/" "$HOST:$BROWSER/pages/"

only=""
if [[ $action == sound ]]; then
	only=sound
	echo "Testing sound. Turn the volume up: the device should play three high notes, then a low one, twice."
else
	echo "Testing. Pages will open on the device for about a minute and a half; don't press anything."
fi
mkdir -p "$results"
remote python3 - "$BROWSER/test" $only <"$ROOT/device/browser/check.py" | tee "$results/report.txt" || true
sync --delete --exclude "*.txt" "$HOST:$BROWSER/test/" "$results/" || true
# The log of what was opened from the menu since last time.
remote "cat /userdata/system/logs/art-browser.log 2>/dev/null || true" >"$results/menu.txt" || true
remote "tr -d '\\0' </proc/device-tree/model; echo; uname -r; grep ' /userdata ' /proc/mounts; ls /dev/dri" >>"$results/report.txt" || true

echo "Adding the Web row:"
remote python3 - <"$ROOT/device/browser/list_pages.py"
sync "$ROOT/systems/es_systems_artconsole_web.cfg" "$HOST:$configs/"
echo "Restarting the menu"
remote batocera-es-swissknife --restart
echo "Saved the results to build/browser/test."
