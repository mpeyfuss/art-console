#!/bin/bash
# Batocera runs this just before sleeping. Waking with Wi-Fi connected has been
# reported to freeze the RG SP, so disconnect first. The saved network is kept.
# https://github.com/batocera-linux/batocera.linux/issues/16679
flag=/var/run/art-console-wifi
log=/userdata/system/logs/art-console-sleep.log

rm -f "$flag"
if connmanctl technologies | grep -A5 '/technology/wifi' | grep -q 'Powered = True'; then
	touch "$flag"
	connmanctl disable wifi >/dev/null 2>&1
	for _ in 1 2 3 4 5 6 7 8 9 10; do
		[ "$(cat /sys/class/net/wlan0/operstate 2>/dev/null)" = up ] || break
		sleep 0.3
	done
	echo "$(date '+%F %T') sleeping, Wi-Fi turned off" >>"$log"
else
	echo "$(date '+%F %T') sleeping, Wi-Fi was already off" >>"$log"
fi
sync
