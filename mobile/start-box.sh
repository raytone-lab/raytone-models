#!/bin/bash
# Run as the logged-in desktop user, with the bundled desktop app active.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
address=${1:?Pass this box LAN IPv4 address}
ip -o -4 addr show | awk '{print $4}' | cut -d/ -f1 | grep -Fxq "$address" || { echo 'Address not assigned to this box' >&2; exit 1; }
export RAYTONE_MODELS_APP=${RAYTONE_MODELS_APP:-/usr/share/raytone-models/app}
qs ipc -p "$RAYTONE_MODELS_APP" show | grep -q 'target mobile' || { echo 'Start the matching desktop build first' >&2; exit 1; }
exec node dev/connect.mjs "$address" "$address" "${2:-4197}"
