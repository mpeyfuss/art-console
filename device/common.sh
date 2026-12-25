# shellcheck shell=bash disable=SC2034,SC2029
# Shared by the device scripts. They all take --to, for a device that isn't AC1:
#   --to AC2             its name on the network, so root@AC2.local
#   --to 192.168.1.50    or its address, if the name doesn't resolve
# To change the default instead, set ART_CONSOLE_HOST to the whole address, like root@AC2.local.
HOST="${ART_CONSOLE_HOST:-root@AC1.local}"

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
			echo "--to needs the device's name or address, like: --to AC2" >&2
			exit 2
		fi
		[[ $HOST == *[.:@]* ]] || HOST="$HOST.local"
		[[ $HOST == *@* ]] || HOST="root@$HOST"
		;;
	*) rest+=("$1") ;;
	esac
	shift
done
set -- ${rest[@]+"${rest[@]}"} # macOS's bash calls an empty array unset
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Reuse one connection so a password is only asked for once per run.
SSH_DIR="$(mktemp -d "${TMPDIR:-/tmp}/artc.XXXXXX")"
SSH_OPTS=(-o ConnectTimeout=8 -o ControlMaster=auto -o "ControlPath=$SSH_DIR/s" -o ControlPersist=60)
cleanup() {
	ssh "${SSH_OPTS[@]}" -O exit "$HOST" 2>/dev/null || true
	rm -rf "$SSH_DIR"
}
trap cleanup EXIT

remote() { ssh "${SSH_OPTS[@]}" "$HOST" "$@"; }
