"""Run in an independent user unit: changing IP restarts the HTTP gateway."""
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

import gi
gi.require_version('NM', '1.0')
from gi.repository import GLib, NM
from box_wifi import nm

ROOT = Path(os.environ['XDG_RUNTIME_DIR']) / 'raytone-wifi'
LAN = tuple(map(ipaddress.ip_network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))


def managed_hotspot(previous):
    return (Path('/run/raytone-hotspot').is_dir() and
            nm('-g', '802-11-wireless.mode', 'connection', 'show', 'uuid', previous) == ['ap'] and
            subprocess.run(['systemctl', 'is-active', '--quiet', 'raytone-hotspot.service']).returncode == 0)


def hotspot_service(action):
    subprocess.run(['/usr/bin/sudo', '-n', '/usr/bin/systemctl', action, 'raytone-hotspot.service'],
                   check=True, timeout=60)


def lan_ready(device):
    addresses = nm('-g', 'IP4.ADDRESS', 'device', 'show', device)
    return any(ipaddress.ip_interface(value).ip in network for value in addresses if value for network in LAN)


def write(state, phase):
    state['phase'] = phase
    tmp = ROOT / 'next'
    tmp.write_text(json.dumps(state))
    tmp.replace(ROOT / 'state')


def current(device):
    return next((s.split(':')[2] for s in nm('-f','TYPE,DEVICE,UUID','connection','show','--active')
                 if s.startswith(('wifi:'+device+':','802-11-wireless:'+device+':'))), None)


def activate(device, uid):
    nm('--wait','15','connection','up','uuid',uid,'ifname',device)
    if current(device) != uid:
        raise RuntimeError('activation failed')


def profile(data):
    config = NM.SimpleConnection.new()
    config.add_setting(NM.SettingConnection.new())
    general = config.get_setting_connection()
    general.props.id = data['ssid']
    general.props.type = '802-11-wireless'
    general.props.uuid = str(uuid.uuid4())
    general.props.interface_name = data['device']
    general.props.autoconnect = False
    wifi = NM.SettingWireless.new()
    wifi.props.ssid = GLib.Bytes.new(data['ssid'].encode())
    wifi.props.mode = 'infrastructure'
    config.add_setting(wifi)
    if data['security'] != 'open':
        auth = NM.SettingWirelessSecurity.new()
        auth.props.key_mgmt = data['security']
        auth.props.psk = data['password']
        config.add_setting(auth)
    config.normalize()
    config.verify()
    return config


def add_profile(client, config, persist=False):
    loop = GLib.MainLoop()
    result = []
    def done(obj, task, *args):
        result.append(task)
        loop.quit()
    client.add_connection_async(config, persist, None, done)
    loop.run()
    return client.add_connection_finish(result[0])


def switch(data):
    device = data['device']
    previous = current(device)
    if not previous:
        raise RuntimeError('no fallback')
    managed = managed_hotspot(previous)
    config = profile(data)
    client = NM.Client.new(None)
    connection = add_profile(client, config)
    uid = connection.get_uuid()
    state = {k:data[k] for k in ('alias','proof','ticket','origin','ssid','device')}
    state.update(until=int(time.time())+120, target=uid)
    saved = False
    try:
        write(state, 'starting')
        print(json.dumps(state), flush=True)
        time.sleep(2)  # allow delivery before changing networks
        if managed:
            hotspot_service('stop')
        activate(device, uid)
        if not lan_ready(device) or current(device) != uid:
            raise RuntimeError('no local IPv4 connection')
        config.get_setting_connection().props.autoconnect = True
        connection.replace_settings_from_connection(config)
        if not connection.commit_changes(True, None):
            raise RuntimeError('could not save Wi-Fi')
        saved = True
        state['until'] = int(time.time()) + 120
        write(state, 'ready')
    finally:
        if not saved:
            write(state, 'restoring')
            try:
                connection.delete(None)
            finally:
                if managed:
                    hotspot_service('start')
                    previous = current(device)
                    if not previous or not managed_hotspot(previous):
                        raise RuntimeError('hotspot not restored')
                elif current(device) != previous:
                    activate(device, previous)
                state.update(until=int(time.time())+120, target=previous)
                write(state, 'restored')


if __name__ == '__main__':
    os.umask(0o077)
    ROOT.mkdir(mode=0o700, exist_ok=True)
    with (ROOT / 'lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        switch(json.load(sys.stdin))
