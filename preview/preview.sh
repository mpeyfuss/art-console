#!/usr/bin/env bash
# Render the theme on this machine at 720x480. Needs Docker.
#
#   preview/preview.sh                          home, collection, viewer, menu
#   preview/preview.sh Return Down shot:second  press keys, then screenshot
#
# BATTERY=5 preview/preview.sh shows a battery at 5% (default 62).
# Uses build/art if it exists. Screenshots go to build/preview/.
set -euo pipefail
cd "$(dirname "$0")/.."

[[ -f build/art/gamelist.xml ]] || {
	echo "Build a collection first: uv run tools/build_collection.py" >&2
	exit 1
}
if [[ $# -eq 0 ]]; then
	set -- shot:home Return wait shot:collection Return wait shot:viewer Escape F1 shot:menu
fi
mkdir -p build/preview build/battery/BAT0
echo "${BATTERY:-62}" >build/battery/BAT0/capacity
echo Discharging >build/battery/BAT0/status
rm -rf build/preview-roms && mkdir -p build/preview-roms/art-meet
cp -R games/meet/*.pygame games/meet/meet build/preview-roms/art-meet/
python3 -B build/preview-roms/art-meet/meet/cover.py games/meet/meet.save.json
python3 device/list_game.py build/preview-roms
docker build -q -t art-console-preview preview >/dev/null
# Drawing without a GPU uses every core it can get, so cap it.
docker run --rm --cpus 2 -e LP_NUM_THREADS=2 \
	-v "$PWD:/project:ro" -v "$PWD/build/art:/art:ro" -v "$PWD/build/preview-roms:/roms:ro" \
	-v "$PWD/build/battery:/sys/class/power_supply:ro" \
	-v "$PWD/build/preview:/shots" art-console-preview "$@"
ls build/preview/*.png
