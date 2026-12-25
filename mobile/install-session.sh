#!/bin/bash
# Run as the graphical user, once per installation. No root or desktop autostart.
set -euo pipefail
cd "$(dirname "$0")"
iface=${1:?Specify the LAN interface}
[[ $# == 1 || ( $# == 2 && $2 == --hotspot ) ]] || { echo 'Usage: install-session.sh INTERFACE [--hotspot]' >&2; exit 2; }
[[ $iface =~ ^[a-zA-Z0-9_.-]+$ ]]
ip link show dev "$iface" >/dev/null
app=${RAYTONE_MODELS_APP:-/usr/share/raytone-models/app}
node_dir=$(dirname "$(command -v node)")
[[ -d $app && -x /usr/bin/raytone-models-app && -d node_modules ]]
units=$HOME/.config/systemd/user
mkdir -p "$units"
if [[ ${2:-} == --hotspot ]]; then
  if systemctl cat raytone-hotspot.service >/dev/null 2>&1; then
    echo 'This image already manages the hotspot. Do not install a second manager.' >&2
    exit 1
  fi
  /usr/bin/python3 dev/hotspot.py provision "$iface"
  cat > "$units/raytone-mobile-hotspot.service" <<UNIT
[Unit]
Description=Raytone offline setup hotspot
PartOf=graphical-session.target
[Service]
WorkingDirectory=$PWD
UMask=0077
ExecStart=/usr/bin/python3 dev/hotspot.py watch $iface
Restart=on-failure
RestartSec=15
[Install]
WantedBy=graphical-session.target
UNIT
fi
cat > "$units/raytone-mobile-gateway.service" <<UNIT
[Unit]
Description=Raytone mobile gateway
PartOf=graphical-session.target
StartLimitIntervalSec=0
[Service]
WorkingDirectory=$PWD
Environment="PATH=$node_dir:/usr/local/bin:/usr/bin:/bin"
Environment="RAYTONE_MODELS_APP=$app"
Environment=RAYTONE_LAUNCH=1
Environment=RAYTONE_INTERFACE=$iface
ExecStart=/bin/bash ./start-box.sh @$iface 4197
Restart=always
RestartSec=5
[Install]
WantedBy=graphical-session.target
UNIT
cat > "$units/raytone-mobile-desktop.service" <<UNIT
[Unit]
Description=Raytone desktop on demand
PartOf=graphical-session.target
[Service]
Environment="RAYTONE_MODELS_APP=$app"
ExecStart=/usr/bin/raytone-models-app
UNIT
systemctl --user daemon-reload
if [[ ${2:-} == --hotspot ]]; then
  systemctl --user enable raytone-mobile-hotspot.service
  systemctl --user restart raytone-mobile-hotspot.service
fi
systemctl --user enable raytone-mobile-gateway.service
systemctl --user restart raytone-mobile-gateway.service
