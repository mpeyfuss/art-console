#!/bin/bash
# art-console: a wired connection to a computer over the USB-C port.
#
# Batocera runs /boot/boot-custom.sh when it starts, with "start". The console then shows up on the
# computer as a USB network adapter, and device/common.sh finds it by the first half of its hardware
# address. There's no Wi-Fi or name to set up, and nothing else on the network can reach it.
#
# device/deploy.sh usb puts it there, or device/usb-card.sh on a card in this computer.
#
# Both ends of the cable use IPv6's link-local addresses, which computers give themselves, so nothing
# has to hand them out. The console is always fe80::1. It offers no route, so the computer keeps using
# its own internet connection.
gadget=/sys/kernel/config/usb_gadget/art-console
log=/run/art-console-usb.log

start() {
	mountpoint -q /sys/kernel/config || mount -t configfs none /sys/kernel/config || return
	[ -z "$(cat "$gadget/UDC" 2>/dev/null)" ] || return 0 # already on

	# The port can take a moment to appear this early.
	port=
	for _ in $(seq 20); do
		port="$(ls /sys/class/udc | head -1)"
		[ -z "$port" ] || break
		sleep 0.5
	done
	[ -n "$port" ] || { echo "This console has no USB port that can do this."; return 1; }

	# Made from the card's own number, so two consoles differ and each stays the same.
	id="$(cat /sys/block/mmcblk*/device/cid 2>/dev/null | head -1 | md5sum | cut -c1-6)"
	tail="${id:0:2}:${id:2:2}:${id:4:2}"

	mkdir -p "$gadget/strings/0x409" "$gadget/configs/c.1" "$gadget/functions/ncm.usb0" || return
	echo 0x1d6b >"$gadget/idVendor" # the numbers Linux uses for this
	echo 0x0104 >"$gadget/idProduct"
	echo "Art Console" >"$gadget/strings/0x409/manufacturer"
	echo "Art Console" >"$gadget/strings/0x409/product"
	echo "$id" >"$gadget/strings/0x409/serialnumber"
	if [ ! -e "$gadget/configs/c.1/ncm.usb0" ]; then
		echo "02:ac:01:$tail" >"$gadget/functions/ncm.usb0/host_addr" # the computer's end
		echo "02:ac:02:$tail" >"$gadget/functions/ncm.usb0/dev_addr"
		# Batocera's network manager ignores names starting with p2p. Otherwise it could turn Wi-Fi off.
		echo "p2pusb%d" >"$gadget/functions/ncm.usb0/ifname"
		ln -s "$gadget/functions/ncm.usb0" "$gadget/configs/c.1/" || return
	fi
	echo "$port" >"$gadget/UDC" || return

	name="$(grep -l "^02:ac:02:$tail" /sys/class/net/*/address | head -1 | cut -d/ -f5)"
	[ -n "$name" ] || { echo "The network adapter didn't appear."; return 1; }
	ip link set "$name" up
	ip -6 addr add fe80::1/64 dev "$name"
	echo "On, as $name"
}

case "$1" in
# In the background, so nothing here can hold up starting the console.
start) start >"$log" 2>&1 </dev/null & ;;
stop) [ ! -e "$gadget/UDC" ] || echo "" >"$gadget/UDC" ;;
esac
exit 0
