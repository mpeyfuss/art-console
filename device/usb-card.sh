#!/usr/bin/env bash
# Turn on the USB cable connection on a Batocera card that's in this computer, so a new console
# never has to join Wi-Fi. Run it after flashing, before the card goes in the console.
#
#   device/usb-card.sh
#   device/usb-card.sh /Volumes/BATOCERA   if it doesn't find the card
set -euo pipefail
script="$(cd "$(dirname "$0")" && pwd)/usb/boot-custom.sh"
is_card() { [[ -f $1/batocera-boot.conf || -f $1/boot/batocera ]]; }

if [[ $# -gt 0 ]]; then
	cards=("${1%/}")
	is_card "${cards[0]}" || { echo "${cards[0]} is not a Batocera card." >&2; exit 1; }
else
	cards=()
	for volume in /Volumes/*; do
		if is_card "$volume"; then cards+=("$volume"); fi
	done
	if [[ ${#cards[@]} -ne 1 ]]; then
		echo "Found ${#cards[@]} Batocera cards. Insert one, or pass its path: device/usb-card.sh /Volumes/BATOCERA" >&2
		exit 1
	fi
fi

target="${cards[0]}/boot-custom.sh"
if [[ -e $target ]] && ! grep -q "^# art-console:" "$target"; then
	echo "$target already exists and is not from this project. Move it first." >&2
	exit 1
fi
cp "$script" "$target"
echo "USB access enabled. Eject ${cards[0]} and boot the console with it."
