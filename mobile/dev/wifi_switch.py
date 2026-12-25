"""Run in an independent user unit: changing IP restarts the HTTP gateway."""
import fcntl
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
        activate(device, uid)
        write(state, 'ready')
        deadline = time.monotonic() + max(0, state['until'] - time.time())
        while time.monotonic() < deadline:
            if (ROOT / state['ticket']).exists():
                if current(device) != uid:
                    break
                # RemoteConnection snapshots omit secrets; restore the original
                # settings before persisting so a reboot can reconnect.
                config.get_setting_connection().props.autoconnect = True
                connection.replace_settings_from_connection(config)
                if not connection.commit_changes(True, None):
                    break
                saved = True
                write(state, 'saved')
                return
            time.sleep(.25)
    finally:
        (ROOT / state['ticket']).unlink(missing_ok=True)
        if not saved:
            write(state, 'restoring')
            try:
                connection.delete(None)
            finally:
                if current(device) != previous:
                    activate(device, previous)
                state.update(until=int(time.time())+120, target=previous)
                write(state, 'restored')


if __name__ == '__main__':
    os.umask(0o077)
    ROOT.mkdir(mode=0o700, exist_ok=True)
    with (ROOT / 'lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        switch(json.load(sys.stdin))
