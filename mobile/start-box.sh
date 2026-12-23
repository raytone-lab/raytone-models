#!/bin/bash
# Start only the gateway. The desktop app is launched on authenticated demand.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
address=${1:?Provide the box IPv4 address or @interface}
if [[ $address == @* ]]; then
  iface=${address#@}
  address=$(ip -o -4 addr show dev "$iface" scope global | awk '$4 ~ /^(192\.168|10|172\.(1[6-9]|2[0-9]|3[01]))\./ {split($4,a,"/");print a[1];exit}')
fi
ip -o -4 addr show | awk '{print $4}' | cut -d/ -f1 | grep -Fxq "$address" || exit 1
export RAYTONE_MODELS_APP=${RAYTONE_MODELS_APP:-/usr/share/raytone-models/app}
exec node dev/connect.mjs "$address" "$address" "${2:-4197}"
