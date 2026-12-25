#!/bin/bash
# Runs inside the container: start the menu, press keys, save screenshots.
# Each argument is a key to press (Down, Return, F1, ...), "wait" or "shot:name".
set -euo pipefail

config=/userdata/system/configs/emulationstation
mkdir -p "$config" /userdata/{themes,roms/{tic80,pico8},system/logs}
cp /project/systems/es_systems_artconsole.cfg /project/preview/es_input.cfg "$config/"
ln -s /project/theme /userdata/themes/art-console
cp -R /art /userdata/roms/art
cp -R /roms/. /userdata/roms/
touch /userdata/roms/tic80/{One,Two,Three}.tic /userdata/roms/pico8/Four.p8
cat >"$config/es_settings.cfg" <<XML
<?xml version="1.0"?>
<config>
	<string name="ThemeSet" value="art-console" />
	<string name="CollectionSystemsAuto" value="" />
	<bool name="InvertButtons" value="true" />
	<bool name="QuickSystemSelect" value="false" />
	<bool name="QuickJumpLetter" value="true" />
</config>
XML

export HOME=/userdata/system DISPLAY=:9 SDL_AUDIODRIVER=dummy LIBGL_ALWAYS_SOFTWARE=1
Xvfb :9 -screen 0 720x480x24 >/dev/null 2>&1 &
for _ in $(seq 50); do xdotool getdisplaygeometry >/dev/null 2>&1 && break; sleep 0.1; done
emulationstation --windowed --resolution 720 480 --no-splash >/tmp/es.log 2>&1 &
es=$!
sleep 5

for step in "$@"; do
	if ! kill -0 $es 2>/dev/null; then
		echo "EmulationStation exited early:" >&2
		tail -20 /tmp/es.log >&2
		exit 1
	fi
	case "$step" in
	wait) sleep 2 ;;
	shot:*) sleep 0.8; xwd -silent -root | convert xwd:- "/shots/${step#shot:}.png" ;;
	*) xdotool key "$step"; sleep 0.4 ;;
	esac
done
grep -hiE 'error|warn' "$config"/es_log* >/shots/log.txt || true
