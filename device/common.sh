# shellcheck shell=bash disable=SC2034,SC2029
# Shared by the device scripts. They use the console plugged in with a USB cable, if there is one,
# and batocera on Wi-Fi if not. They all take --to, to say which:
#   --to usb             only the cable, never Wi-Fi
#   --to AC2             a name on the network, so root@AC2.local
#   --to 192.168.1.50    or its address, if the name doesn't resolve
# To always use the same one, set ART_CONSOLE_HOST to the whole address, like root@AC2.local.
HOST="${ART_CONSOLE_HOST:-}"

# Sourced without arguments, so this takes --to out of the script's own.
rest=()
while [[ $# -gt 0 ]]; do
	case "$1" in
	--to | --to=*)
		if [[ $1 == --to ]]; then
			shift
			HOST="${1:-}"
		else
			HOST="${1#--to=}"
		fi
		if [[ -z $HOST || $HOST == -* ]]; then
			echo "--to requires a hostname, an IP or usb. Example: --to AC2" >&2
			exit 2
		fi
		if [[ $HOST != usb ]]; then
			[[ $HOST == *[.:@]* ]] || HOST="$HOST.local"
			[[ $HOST == *@* ]] || HOST="root@$HOST"
		fi
		;;
	*) rest+=("$1") ;;
	esac
	shift
done
set -- ${rest[@]+"${rest[@]}"} # macOS's bash calls an empty array unset
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Reuse one connection so a password is only asked for once per run. A script that runs another one
# passes its connection on.
if [[ -n ${ART_CONSOLE_SSH_DIR:-} ]]; then
	SSH_DIR="$ART_CONSOLE_SSH_DIR"
else
	SSH_DIR="$(mktemp -d "${TMPDIR:-/tmp}/artc.XXXXXX")"
	trap 'disconnect; rm -rf "$SSH_DIR"' EXIT
fi
SSH_BASE=(-o ConnectTimeout=8 -o ControlMaster=auto -o "ControlPath=$SSH_DIR/s" -o ControlPersist=60 -o NumberOfPasswordPrompts=4)
SSH_OPTS=("${SSH_BASE[@]}")
WANTED="$HOST"

# Try Batocera's default password before asking for one. That uses up one of the four tries above.
export SSH_ASKPASS="$ROOT/device/askpass.sh" SSH_ASKPASS_REQUIRE=force ART_CONSOLE_ASKPASS_DIR="$SSH_DIR"

# The network adapters that are consoles on a cable, as "en9 02:ac:01:12:34:56".
# device/usb/boot-custom.sh sets that address.
cables() { ifconfig 2>/dev/null | awk '/^[^ \t]/ { sub(/:$/, "", $1); name = $1 } $1 == "ether" && $2 ~ /^02:ac:01:/ { print name, $2 }'; }

# Work out which console is meant. The cable's adapter can have another name after a restart, so
# wait_for_device asks again.
find_device() {
	local cable
	SSH_OPTS=("${SSH_BASE[@]}")
	HOST="$WANTED"
	if [[ -n $HOST && $HOST != usb ]]; then
		ADDRESS="${HOST#*@}"
		return
	fi
	cable="$(cables)"
	if [[ $cable == *$'\n'* ]]; then
		echo "Multiple consoles connected over USB. Disconnect the others, or use --to with a hostname." >&2
		return 1
	elif [[ -n $cable ]]; then
		# Every console is fe80::1 on its own cable, so the adapter says which one is meant, and ssh
		# remembers each by its hardware address.
		HOST=root@art-console-usb
		ADDRESS="fe80::1%${cable% *}"
		SSH_OPTS+=(-o "HostName=fe80::1%%${cable% *}" -o "HostKeyAlias=art-console-${cable#* }" -o StrictHostKeyChecking=accept-new)
	elif [[ $HOST == usb ]]; then
		echo "No console found over USB. Check that it is awake. For first-time setup, see \"Connect over USB\" in the README." >&2
		return 1
	else
		HOST=root@batocera.local
		ADDRESS=batocera.local
	fi
}

disconnect() { ssh "${SSH_OPTS[@]}" -O exit "$HOST" 2>/dev/null || true; }

remote() { ssh "${SSH_OPTS[@]}" "$HOST" "$@"; }

# Whether its ssh is answering. Never asks for a password.
answers() { find_device 2>/dev/null && [[ -n "$(ssh-keyscan -T 3 -t ed25519 "$ADDRESS" 2>/dev/null)" ]]; }

# Wait up to this many seconds for the console to answer.
wait_for_device() {
	local end=$((SECONDS + $1))
	until answers; do
		((SECONDS < end)) || return 1
		sleep 2
	done
}

need_device() {
	remote 'test -d /userdata/system' && return
	echo "Could not connect to $HOST. Check that the console is awake and connected." >&2
	echo "If ssh reported \"No route to host\", allow this terminal app in" >&2
	echo "System Settings > Privacy & Security > Local Network." >&2
	exit 1
}

# device/new.sh sets this, because it waits for the console to be plugged in.
[[ -n ${FIND_LATER:-} ]] || find_device || exit 1
