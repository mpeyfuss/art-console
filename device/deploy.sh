#!/usr/bin/env bash
# Copy the project to the device and restart its menu.
#
#   device/deploy.sh                 everything
#   device/deploy.sh theme           just the skin (also: systems, sleep, art)
set -euo pipefail
source "$(dirname "$0")/common.sh"

parts=("$@")
[[ ${#parts[@]} -eq 0 ]] && parts=(theme systems sleep art)
for part in "${parts[@]}"; do
	case "$part" in
	theme | systems | sleep | art) ;;
	*) echo "Unknown part: $part (use theme, systems, sleep or art)" >&2; exit 2 ;;
	esac
	if [[ $part == art && ! -f "$ROOT/build/art/gamelist.xml" ]]; then
		echo "No art built yet. Run: uv run tools/build_collection.py" >&2
		exit 1
	fi
done

remote 'test -d /userdata/system' || {
	echo "Can't reach a Batocera device at $HOST. Is it awake and on Wi-Fi?" >&2
	echo "If ssh said \"No route to host\", macOS may be blocking this terminal app: allow it in" >&2
	echo "System Settings > Privacy & Security > Local Network." >&2
	exit 1
}

# No owner or permission flags: /userdata may be on a filesystem without them.
sync() { rsync -rt -e "ssh ${SSH_OPTS[*]}" "$@"; }

for part in "${parts[@]}"; do
	echo "Copying $part"
	case "$part" in
	theme)
		remote mkdir -p /userdata/themes/art-console
		sync --delete --exclude .DS_Store "$ROOT/theme/" "$HOST:/userdata/themes/art-console/"
		;;
	systems)
		remote mkdir -p /userdata/system/configs/emulationstation
		sync "$ROOT/systems/es_systems_artconsole.cfg" "$HOST:/userdata/system/configs/emulationstation/"
		;;
	sleep)
		# Batocera's own hooks: it runs whatever is executable in these two folders.
		remote mkdir -p /userdata/system/configs/emulationstation/scripts/suspend /userdata/system/configs/emulationstation/scripts/resume
		sync --exclude .DS_Store "$ROOT/device/sleep/" "$HOST:/userdata/system/configs/emulationstation/scripts/"
		remote chmod +x /userdata/system/configs/emulationstation/scripts/suspend/art-console-wifi.sh /userdata/system/configs/emulationstation/scripts/resume/art-console-wifi.sh
		;;
	art)
		# This mirrors build/art, so make sure the folder is ours before deleting from it.
		# shellcheck disable=SC2016 # expands on the device
		remote 'd=/userdata/roms/art; [ ! -d $d ] || [ -z "$(ls -A $d)" ] || [ -e $d/.art-console ]' || {
			echo "/userdata/roms/art has files this project didn't put there. Move them first." >&2
			exit 1
		}
		remote mkdir -p /userdata/roms/art
		sync --delete --exclude .DS_Store "$ROOT/build/art/" "$HOST:/userdata/roms/art/"
		;;
	esac
done

echo "Restarting the menu"
remote batocera-es-swissknife --restart
