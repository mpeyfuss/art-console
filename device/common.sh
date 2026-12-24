# shellcheck shell=bash disable=SC2034,SC2029
# Shared by the device scripts. Set ART_CONSOLE_HOST to the device's address if
# the default name doesn't resolve on your network.
HOST="${ART_CONSOLE_HOST:-root@AC1.local}"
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
