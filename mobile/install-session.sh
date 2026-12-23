#!/bin/bash
# Run as the graphical user, once per installation. No root or desktop autostart.
set -euo pipefail
cd "$(dirname "$0")"
iface=${1:?Specify the LAN interface}
[[ $iface =~ ^[a-zA-Z0-9_.-]+$ ]]
ip link show dev "$iface" >/dev/null
app=${RAYTONE_MODELS_APP:-/usr/share/raytone-models/app}
node_dir=$(dirname "$(command -v node)")
[[ -d $app && -x /usr/bin/raytone-models-app && -d node_modules ]]
units=$HOME/.config/systemd/user
mkdir -p "$units"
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
systemctl --user enable raytone-mobile-gateway.service
systemctl --user restart raytone-mobile-gateway.service
