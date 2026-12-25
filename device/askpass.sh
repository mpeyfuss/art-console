#!/usr/bin/env bash
# ssh runs this when it needs a password (device/common.sh sets that up). It answers with Batocera's
# default one first. If the console has another, or ssh asks something else, it asks you.
default=linux
tried="$ART_CONSOLE_ASKPASS_DIR/tried.$PPID" # ssh's own number, so every new connection starts over

if [[ $1 == *[Pp]assword:* ]]; then
	if [[ ! -e $tried ]]; then
		touch "$tried"
		echo "$default"
		exit
	elif [[ ! -s $tried ]]; then
		echo told >"$tried"
		echo "The default password was rejected." 2>/dev/null >/dev/tty
	fi
fi

{ exec 3<>/dev/tty; } 2>/dev/null || exit 1 # nobody to ask
printf '%s' "$1" >&3
if [[ $1 != *yes/no* ]]; then
	settings="$(stty -g <&3)"
	trap 'stty "$settings" <&3; echo >&3' EXIT
	trap 'exit 1' INT TERM HUP
	stty -echo <&3
fi
IFS= read -r answer <&3 || exit 1
printf '%s\n' "$answer"
