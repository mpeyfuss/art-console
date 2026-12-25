#!/usr/bin/env bash
# Upgrade Batocera on the device from this computer, so the device doesn't need the internet.
# Your art, games, settings and saves stay.
#
#   device/upgrade.sh                newest stable version
#   device/upgrade.sh 44             a certain stable version
#   device/upgrade.sh butterfly      the development version
#   device/upgrade.sh --to AC2       a device with another name, or its address
#
# The download is about 2.3 GB. It's kept in build/batocera for the next console.
set -euo pipefail
source "$(dirname "$0")/common.sh"

case "${1:-stable}" in
stable) folder=stable/last ;;
butterfly) folder=butterfly/last ;;
[0-9]*) [[ $1 =~ ^[0-9.]+$ ]] && folder="stable/$1" || { echo "Not a version: $1" >&2; exit 2; } ;;
*) echo "Use: device/upgrade.sh [--to name] [stable | butterfly | 44]" >&2; exit 2 ;;
esac

need_device
board="$(remote cat /boot/boot/batocera.board)"
installed="$(remote cat /usr/share/batocera/batocera.version)"
[[ $board =~ ^[a-z0-9-]+$ ]] || { echo "Could not read the console model." >&2; exit 1; }
url="https://updates.batocera.org/$board/$folder"
available="$(curl -fsSL -m 20 "$url/batocera.version")" || {
	echo "No $folder release for $board, or the download server is unreachable: $url" >&2
	exit 1
}
echo "Installed: $installed"
echo "Available: $available"
if [[ $installed == "$available" ]]; then
	echo "Already up to date."
	exit
fi
read -rp "Install $available? Keep the lid open and the console powered. [y/N] " reply || reply=
[[ $reply == [yY]* ]] || { echo "Canceled."; exit 1; }

# One folder per version, so an unfinished download is never continued with another version's file.
store="$ROOT/build/batocera/$board/$(tr -c 'A-Za-z0-9.\n' '-' <<<"$available")"
file="$store/boot.tar.xz"
mkdir -p "$store"
sum="$(curl -fsSL -m 20 "$url/boot.tar.xz.md5" | cut -d' ' -f1)"
[[ $sum =~ ^[0-9a-f]{32}$ ]] || { echo "No checksum published for this version. Canceled." >&2; exit 1; }
if [[ ! -f $file ]]; then
	echo "Downloading"
	curl -fL -C - --progress-bar "$url/boot.tar.xz" -o "$file.part"
	mv "$file.part" "$file"
fi
echo "Verifying checksum"
if [[ "$(openssl md5 -r "$file" | cut -d' ' -f1)" != "$sum" ]]; then
	rm -f "$file"
	echo "Checksum mismatch. The download was deleted. Run this again." >&2
	exit 1
fi
printf '%s\n' "$sum" >"$file.md5"

need=$(($(wc -c <"$file") / 1048576 + 50))
free="$(remote df -Pm /userdata | awk 'END { print $4 }')"
have="$(remote 'du -m /userdata/system/upgrade/boot.tar.xz 2>/dev/null || true' | cut -f1)" # from a run that stopped
if ((free + ${have:-0} < need)); then
	echo "Not enough space on the card: $need MB needed, $free MB free." >&2
	exit 1
fi
echo "Copying to the console"
remote mkdir -p /userdata/system/upgrade
rsync -t --partial --progress -e "ssh ${SSH_OPTS[*]}" "$file" "$file.md5" "$HOST:/userdata/system/upgrade/"

# Batocera's own updater. It checks the file again, and that it's for this model. It needs a terminal
# (-tt), or it writes what went wrong to a file and deletes it.
echo "Installing. Do not power off the console."
ssh "${SSH_OPTS[@]}" -tt "$HOST" batocera-upgrade --media-upgrade || {
	echo "Upgrade failed. See the error above. The console was not restarted." >&2
	exit 1
}

echo "Restarting the console"
remote 'sync; nohup sh -c "sleep 1; reboot" >/dev/null 2>&1 </dev/null &'
disconnect
for _ in $(seq 30); do
	answers || break
	sleep 2
done
if ! wait_for_device 300; then
	echo "No response from the console after 5 minutes. Check its screen. If it booted normally, the new" >&2
	echo "version may have changed USB or Wi-Fi behavior." >&2
	exit 1
fi
now="$(remote cat /usr/share/batocera/batocera.version)" # may ask for the password again
if [[ $now != "$available" ]]; then
	echo "The console is running $now, expected $available." >&2
	exit 1
fi
echo "Upgraded to $now."
