import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import time

from box_wifi import nm, parse_rows, prescan_path, wifi_list


def provision(device, directory):
    from wifi_switch import NM, add_profile, profile

    name = socket.gethostname().split('.')[0].lower()
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,30}[a-z0-9]', name) or name == 'localhost':
        raise ValueError('Set a unique device hostname (2–32 characters) first')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    record = directory / 'hotspot.json'
    image = directory / 'hotspot.png'
    if record.exists():
        stored = json.loads(record.read_text())
        if stored['device'] != device or stored['ssid'] != name or not image.exists():
            raise RuntimeError('Check the existing hotspot configuration before provisioning')
        nm('-f', 'connection.uuid', 'connection', 'show', 'uuid', stored['uuid'])
        return
    password = secrets.token_urlsafe(18)
    config = profile(dict(device=device, ssid=name, security='wpa-psk', password=password))
    config.get_setting_connection().props.id = 'Raytone Setup ' + name
    config.get_setting_wireless().props.mode = 'ap'
    ipv4 = config.get_setting_ip4_config()
    ipv4.props.method = 'shared'
    ipv4.props.never_default = True
    ipv4.add_address(NM.IPAddress.new(socket.AF_INET, '192.168.50.1', 24))
    config.get_setting_ip6_config().props.method = 'disabled'
    config.verify()
    png = subprocess.run(['node', '--input-type=module', '-e',
        "import qr from 'qrcode'; import fs from 'node:fs'; process.stdout.write(await qr.toBuffer(fs.readFileSync(0,'utf8'),{scale:12}))"],
        input=f'WIFI:T:WPA;S:{name};P:{password};;'.encode(), stdout=subprocess.PIPE,
        check=True, timeout=10).stdout
    connection = add_profile(NM.Client.new(None), config, persist=True)
    try:
        image.write_bytes(png)
        record.write_text(json.dumps(dict(device=device, ssid=name, uuid=connection.get_uuid())))
    except OSError:
        connection.delete(None)
        raise


def disconnected(device):
    return f'{device}:wifi:disconnected' in nm('-f', 'DEVICE,TYPE,STATE', 'device', 'status')


def recover(device, uid):
    if not disconnected(device):
        return
    root = prescan_path().parent
    root.mkdir(mode=0o700, exist_ok=True)
    with (root / 'lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if not disconnected(device):
            return
        fields = nm('-f', '802-11-wireless.mode,802-11-wireless-security.key-mgmt',
                    'connection', 'show', 'uuid', uid)
        if not any(row.endswith(':ap') for row in fields) or not any(row.endswith(':wpa-psk') for row in fields):
            raise RuntimeError('Expected a protected hotspot profile')
        try:
            _, nearby = parse_rows(wifi_list(device, refresh=True))
            tmp = root / 'nearby.tmp'
            tmp.write_text(json.dumps(dict(device=device, at=time.time(), networks=nearby)))
            tmp.replace(prescan_path())
        except (OSError, subprocess.SubprocessError):
            pass
        if disconnected(device):
            nm('--wait', '15', 'connection', 'up', 'uuid', uid, 'ifname', device)


def watch(device, directory):
    stored = json.loads((directory / 'hotspot.json').read_text())
    if stored['device'] != device:
        raise ValueError('Hotspot interface mismatch')
    since = None
    while True:
        if not disconnected(device):
            since = None
        elif since is None:
            since = time.monotonic()
        elif time.monotonic() - since >= 25:
            recover(device, stored['uuid'])
            since = None
        time.sleep(5)


if __name__ == '__main__':
    os.umask(0o077)
    directory = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'raytone-mobile'
    action, device = sys.argv[1:]
    {'provision': provision, 'watch': watch}[action](device, directory)
