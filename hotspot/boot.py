#!/usr/bin/python3 -I
"""Give NetworkManager one chance to connect at boot, then leave it alone."""
import os
import subprocess
import time


def nmcli(*args):
    return subprocess.check_output(
        ['nmcli', '-t', *args], text=True, timeout=5, env=dict(os.environ, LC_ALL='C')
    ).splitlines()


def connected():
    # This includes an existing AP. Never replace a network already in use.
    return any(row.startswith('wifi:connected') for row in
               nmcli('-f', 'TYPE,STATE', 'device', 'status'))


def saved_wifi():
    for row in nmcli('-f', 'TYPE,UUID', 'connection', 'show'):
        kind, _, uid = row.partition(':')
        if kind in ('802-11-wireless', 'wifi'):
            mode = nmcli('-g', '802-11-wireless.mode', 'connection', 'show', 'uuid', uid)
            # An unset wireless mode defaults to infrastructure.
            if not mode or mode[0] in ('', 'infrastructure'):
                return True
    return False


def main():
    if connected():
        print('Wi-Fi already active. Skipping hotspot.')
        return
    nmcli('radio', 'wifi', 'on')
    start = time.monotonic()
    delay = 30 if saved_wifi() else 5
    print(f'Waiting up to {delay}s for Wi-Fi.', flush=True)
    while (remaining := start + delay - time.monotonic()) > 0:
        if connected():
            print('Wi-Fi connected. Skipping hotspot.')
            return
        time.sleep(min(1, remaining))
    if not connected():
        print('No Wi-Fi connection. Starting hotspot.', flush=True)
        subprocess.run(['systemctl', 'start', 'raytone-hotspot.service'], check=True)


if __name__ == '__main__':
    main()
