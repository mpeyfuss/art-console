#!/usr/bin/env bash
# Collects what this repository puts on a console, except name that xcopy's art: the owner page, the
# fonts, and the games' code. art-console-os's build and tools/release.py both use it.
#
#   tools/content.sh FOLDER   FOLDER is /usr/share/art-console in the system
#
# VERSION is what the owner page says. Without it, that comes from the last tag.
set -euo pipefail
to="$(mkdir -p "$1" && cd "$1" && pwd)"
cd "$(dirname "$0")/.."
tools/build_page.py
mkdir -p "$to/page" "$to/games/meet/fonts" "$to/fonts"
copy() { rsync -rt --delete --exclude .DS_Store --exclude __pycache__ "$@"; }
copy --exclude /version build/page/ "$to/page/"
{
	if [[ -n ${VERSION:-} ]]; then echo "$VERSION"; else git describe --tags --match 'v[0-9]*' --dirty=+ | sed 's/^v//'; fi
	git log -1 --format=%ct
} >"$to/page/version"
copy fonts/ "$to/fonts/"
cp games/name-that-xcopy/*.pygame games/one-line/*.pygame games/swing/*.pygame games/paper-cut/*.pygame games/meet/*.pygame "$to/games/"
for game in one-line swing paper-cut; do
	mkdir -p "$to/games/$game"
	cp "games/$game/cover.png" "$to/games/$game/"
done
copy --exclude /fonts/ --exclude /you.png games/meet/meet/ "$to/games/meet/"
cp fonts/{HostGrotesk-SemiBold,HostGrotesk-Regular,GeistMono-Regular}.ttf "$to/games/meet/fonts/"
