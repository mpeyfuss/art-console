#!/usr/bin/env bash
# Open a shell on the device, or run one command there.
#
#   device/ssh.sh
#   device/ssh.sh batocera-version
#   device/ssh.sh --to AC2           a device with another name, or its address
set -euo pipefail
source "$(dirname "$0")/common.sh"
remote "$@"
