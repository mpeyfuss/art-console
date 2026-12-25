#!/usr/bin/env bash
# Copy the project to the device and restart its menu.
#
#   device/deploy.sh                 everything but art
#   device/deploy.sh theme           only the theme (also: usb, systems, sleep, page, games, meet, settings)
#   device/deploy.sh art             replace the console's art with build/art
#   device/deploy.sh art --replace   the same, even if its owner has changed the art on it
#   device/deploy.sh --to AC2 theme  a device with another name, or its address
set -euo pipefail
source "$(dirname "$0")/common.sh"
source "$ROOT/device/browser/install.sh"

has_live_art() { compgen -G "$ROOT/build/art-live/*.sh" >/dev/null; }

# Art isn't in the list: a console starts without any, and it's its owner's after that.
parts=() replace=""
for arg in "$@"; do
	if [[ $arg == --replace ]]; then replace=1; else parts+=("$arg"); fi
done
[[ ${#parts[@]} -eq 0 ]] && parts=(usb theme systems sleep page games meet settings)
for part in "${parts[@]}"; do
	case "$part" in
	usb | theme | systems | sleep | page | art | games | meet | settings) ;;
	*) echo "Unknown part: $part (use usb, theme, systems, sleep, page, art, games, meet or settings)" >&2; exit 2 ;;
	esac
	if [[ $part == art && ! -f "$ROOT/build/art/gamelist.xml" ]]; then
		echo "No built art. Run: uv run tools/build_collection.py" >&2
		exit 1
	fi
	if [[ $part == art ]] && has_live_art; then need_browser; fi
	if [[ $part == page ]]; then "$ROOT/tools/build_page.py"; fi
	if [[ $part == games && ! -f "$ROOT/build/not-xcopy/not-xcopy/works.json" ]]; then
		echo "not xcopy is not built. Run: uv run tools/build_not_xcopy.py" >&2
		exit 1
	fi
done

need_device

# No owner or permission flags: /userdata may be on a filesystem without them.
sync() { rsync -rt -e "ssh ${SSH_OPTS[*]}" "$@"; }

for part in "${parts[@]}"; do
	echo "Deploying $part to $HOST"
	case "$part" in
	usb)
		# Batocera's own hook. /boot is read-only except while this writes to it.
		# shellcheck disable=SC2016 # expands on the device
		remote 'f=/boot/boot-custom.sh; [ ! -e $f ] || grep -q "^# art-console:" $f' || {
			echo "/boot/boot-custom.sh already exists on the console and is not from this project. Move it first." >&2
			exit 1
		}
		if ! remote cmp -s - /boot/boot-custom.sh <"$ROOT/device/usb/boot-custom.sh"; then
			remote 'mount -o remount,rw /boot && cat >/boot/boot-custom.new && mv /boot/boot-custom.new /boot/boot-custom.sh; ok=$?; sync; mount -o remount,ro /boot; exit $ok' <"$ROOT/device/usb/boot-custom.sh"
		fi
		remote bash /boot/boot-custom.sh start
		;;
	theme)
		remote mkdir -p /userdata/themes/art-console
		sync --delete --exclude .DS_Store "$ROOT/theme/" "$HOST:/userdata/themes/art-console/"
		;;
	systems)
		remote mkdir -p /userdata/system/configs/emulationstation
		sync "$ROOT/systems/es_systems_artconsole.cfg" "$HOST:/userdata/system/configs/emulationstation/"
		# The debugging row from device/browser.sh.
		remote 'rm -rf /userdata/system/configs/emulationstation/es_systems_artconsole_web.cfg /userdata/roms/art-web'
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
			echo "/userdata/roms/art contains files that are not from this project. Move them first." >&2
			exit 1
		}
		if [[ -z $replace ]] && remote test -e /userdata/roms/art/.changed-by-owner; then
			echo "The art on this console was edited on the owner page. Deploying would overwrite it." >&2
			echo "To overwrite it: device/deploy.sh art --replace" >&2
			exit 1
		fi
		remote mkdir -p /userdata/roms/art
		sync --delete --exclude .DS_Store "$ROOT/build/art/" "$HOST:/userdata/roms/art/"
		# Works that run in the browser.
		if has_live_art; then
			install_browser
			remote mkdir -p /userdata/roms/art-live
			sync --delete --exclude .DS_Store "$ROOT/build/art-live/" "$HOST:/userdata/roms/art-live/"
			sync "$ROOT/systems/es_systems_artconsole.cfg" "$HOST:/userdata/system/configs/emulationstation/"
		else
			remote 'rm -rf /userdata/roms/art-live'
		fi
		;;
	page)
		# What the owner opens at http://10.10.10.10. It also keeps Art on the home screen when there's no art.
		app=/userdata/system/art-console
		# The version, like 1.2.0, or 1.2.0-3-g4c43eda for the third commit after it. A + marks unsaved work.
		# The second line is when it was made. The page compares updates with it (tools/release.py).
		changes="$(git -C "$ROOT" status --porcelain 2>/dev/null || true)"
		version="$(git -C "$ROOT" describe --tags --match 'v[0-9]*' 2>/dev/null || git -C "$ROOT" log -1 --format='%cs %h' 2>/dev/null || date +%F)"
		{
			echo "${version#v}${changes:++}"
			git -C "$ROOT" log -1 --format=%ct 2>/dev/null || date +%s
		} >"$ROOT/build/page/version"
		remote mkdir -p "$app" /userdata/system/services /userdata/system/logs
		sync --delete --exclude .DS_Store --exclude __pycache__ --exclude /incoming/ "$ROOT/build/page/" "$HOST:$app/"
		sync "$ROOT/device/page/art_console" "$HOST:/userdata/system/services/"
		remote "python3 -B $app/server.py --prepare"
		remote 'batocera-settings-get system.services | grep -qw art_console || batocera-services enable art_console'
		remote bash /userdata/system/services/art_console start
		;;
	games)
		# The systems file points pygame at this folder, so send it too. Saves are in /userdata/saves.
		remote mkdir -p /userdata/roms/art-games /userdata/system/configs/emulationstation
		sync "$ROOT/systems/es_systems_artconsole.cfg" "$HOST:/userdata/system/configs/emulationstation/"
		# Clear out where earlier versions of this script put the game. This comes before the copy
		# because on some cards the old and new names are the same file.
		remote "rm -rf '/userdata/roms/pygame/not-xcopy' '/userdata/roms/pygame/Not XCOPY.pygame' '/userdata/roms/art-games/Not XCOPY.pygame'"
		# Like art, this leaves only what's here: add a game by linking its files into this folder.
		# The list stays, because it has the play counts. list_game.py takes the removed games off it.
		stage="$SSH_DIR/games" # common.sh deletes this folder at the end
		mkdir "$stage"
		ln -s "$ROOT/build/not-xcopy/not-xcopy" "$ROOT/games/not-xcopy/not xcopy.pygame" "$stage/"
		sync -L --delete --exclude .DS_Store --exclude /gamelist.xml "$stage/" "$HOST:/userdata/roms/art-games/"
		remote python3 - <"$ROOT/device/list_game.py"
		;;
	meet)
		remote mkdir -p /userdata/roms/art-meet/meet/fonts /userdata/system/configs/emulationstation
		sync "$ROOT/systems/es_systems_artconsole.cfg" "$HOST:/userdata/system/configs/emulationstation/"
		sync --delete --exclude .DS_Store --exclude __pycache__ --exclude /fonts/ --exclude /you.png "$ROOT/games/meet/meet/" "$HOST:/userdata/roms/art-meet/meet/"
		sync "$ROOT"/theme/fonts/{HostGrotesk-SemiBold,HostGrotesk-Regular,GeistMono-Regular}.ttf "$HOST:/userdata/roms/art-meet/meet/fonts/"
		sync "$ROOT"/games/meet/*.pygame "$HOST:/userdata/roms/art-meet/"
		# Clear out where earlier versions were. The picture and friends are in /userdata/saves, so they stay.
		remote "rm -rf /userdata/roms/art-games/meet /userdata/roms/art-games/meet.pygame /userdata/roms/art-meet/meet.pygame '/userdata/roms/art-meet/your picture.pygame'"
		remote python3 -B /userdata/roms/art-meet/meet/cover.py /userdata/saves/pygame/meet.save.json
		remote python3 - <"$ROOT/device/list_game.py"
		;;
	settings) ;; # below, because it has to be the last thing before the restart
	esac
done

# The running menu writes its own copy of these when it saves, so change them right before it's
# restarted. The restart kills it, so it can't write them back.
if [[ " ${parts[*]} " == *" settings "* ]]; then
	remote python3 - <"$ROOT/device/settings.py"
fi

if [[ ${parts[*]} == usb ]]; then
	echo "USB access enabled. Connect the console with a USB cable."
	exit
fi

echo "Restarting EmulationStation"
remote batocera-es-swissknife --restart
