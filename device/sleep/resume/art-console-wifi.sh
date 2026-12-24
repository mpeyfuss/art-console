#!/bin/bash
# Batocera runs this after waking. Turns Wi-Fi back on if the sleep script turned it off.
flag=/var/run/art-console-wifi
log=/userdata/system/logs/art-console-sleep.log

echo "$(date '+%F %T') awake" >>"$log"
[ -e "$flag" ] || exit 0
rm -f "$flag"
(
	sleep 3
	connmanctl enable wifi
) >/dev/null 2>&1 </dev/null &
