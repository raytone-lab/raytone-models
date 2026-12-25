"""Use fake NetworkManager responses and a virtual clock. Never touch host Wi-Fi."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from hotspot import boot

ROOT = Path(__file__).resolve().parents[1]
START = ROOT / 'hotspot/raytone-hotspot'
UUID = 'b34131db-467f-496d-834d-a09de0f7cc51'


class BootTest(unittest.TestCase):
    def simulate(self, modes=(), connected_at=None, fail=False):
        elapsed = 0
        actions = []

        def sleep(seconds):
            nonlocal elapsed
            elapsed += seconds

        def nmcli(*args):
            if args == ('-f', 'TYPE,STATE', 'device', 'status'):
                if fail:
                    raise subprocess.CalledProcessError(1, 'nmcli')
                up = connected_at is not None and elapsed >= connected_at
                return ['ethernet:connected', 'wifi:connected' if up else 'wifi:disconnected']
            if args == ('-f', 'TYPE,UUID', 'connection', 'show'):
                return ['802-3-ethernet:lan'] + [f'802-11-wireless:{i}' for i in range(len(modes))]
            if args[:5] == ('-g', '802-11-wireless.mode', 'connection', 'show', 'uuid'):
                return [modes[int(args[5])]]
            self.assertEqual(args, ('radio', 'wifi', 'on'))
            actions.append('radio')

        with patch.object(boot, 'nmcli', nmcli), patch.object(boot.time, 'monotonic', lambda: elapsed), \
             patch.object(boot.time, 'sleep', sleep), patch.object(boot.subprocess, 'run') as start:
            boot.main()
            if start.called:
                start.assert_called_once_with(['systemctl', 'start', 'raytone-hotspot.service'], check=True)
                actions.append('start')
        return elapsed, actions

    def test_no_history_or_only_saved_ap(self):
        for modes in ([], ['ap']):
            self.assertEqual(self.simulate(modes), (5, ['radio', 'start']))

    def test_saved_network_unavailable(self):
        for modes in (['infrastructure'], ['ap', 'infrastructure'], ['']):
            self.assertEqual(self.simulate(modes), (30, ['radio', 'start']))

    def test_already_online_does_not_touch_radio(self):
        self.assertEqual(self.simulate(connected_at=0), (0, []))

    def test_connection_during_wait_or_at_deadline_wins(self):
        for modes, second in (([], 5), (['infrastructure'], 4), (['infrastructure'], 30)):
            self.assertEqual(self.simulate(modes, second), (second, ['radio']))

    def test_nm_error_is_not_evidence_of_disconnection(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.simulate(fail=True)


class HotspotTest(unittest.TestCase):
    def run_ap(self, hostname='raytone-ad05', fail=''):
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            stub = tmp / 'stub'
            stub.write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
cmd = Path(sys.argv[0]).name
with open('calls', 'a') as log:
    print(json.dumps([cmd, *sys.argv[1:]]), file=log)
if cmd == os.environ['FAIL']:
    sys.exit(1)
if cmd == 'hostnamectl':
    print(os.environ['HOST'])
if cmd == 'uuidgen':
    print(os.environ['UUID'])
""")
            stub.chmod(0o755)
            (tmp / 'python3').symlink_to(sys.executable)
            for command in ['hostnamectl', 'uuidgen', 'nmcli']:
                (tmp / command).symlink_to(stub)
            env = dict(os.environ, PATH=directory, HOST=hostname, UUID=UUID, FAIL=fail)
            result = subprocess.run([START], env=env, cwd=tmp, capture_output=True, text=True)
            calls = [json.loads(line) for line in (tmp / 'calls').read_text().splitlines()]
            return result, calls

    def test_one_open_shared_profile(self):
        result, calls = self.run_ap()
        self.assertEqual(result.returncode, 0, result.stderr)
        radio, add, up = [c for c in calls if c[0] == 'nmcli']
        self.assertEqual(radio, ['nmcli', 'radio', 'wifi', 'on'])
        self.assertEqual(add[:3], ['nmcli', 'connection', 'add'])
        self.assertEqual(dict(zip(add[3::2], add[4::2], strict=True)), {
            'save': 'no', 'type': 'wifi', 'ifname': '*', 'con-name': 'raytone-ad05',
            'connection.uuid': UUID, 'autoconnect': 'no', 'ssid': 'raytone-ad05',
            'mode': 'ap', 'wifi.ap-isolation': 'yes', 'ipv4.method': 'shared',
            'ipv6.method': 'disabled',
        })
        self.assertEqual(up, ['nmcli', '--wait', '30', 'connection', 'up', 'uuid', UUID])
        self.assertEqual(calls[-1], up)

    def test_bad_ssid_never_touches_wifi(self):
        for name in ('', 'a' * 33):
            with self.subTest(name=name):
                result, calls = self.run_ap(name)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, [['hostnamectl', '--static']])

    def test_no_retry_when_networkmanager_is_unavailable(self):
        result, calls = self.run_ap(fail='nmcli')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual([c[0] for c in calls], ['hostnamectl', 'nmcli'])

    def test_only_boot_check_is_enabled_at_startup(self):
        unit = (ROOT / 'systemd/raytone-hotspot.service').read_text().splitlines()
        self.assertIn('After=NetworkManager.service', unit)
        self.assertIn('Type=oneshot', unit)
        self.assertIn('Restart=no', unit)
        self.assertNotIn('WantedBy=multi-user.target', unit)
        self.assertEqual([s for s in unit if s.startswith('Exec')],
                         ['ExecStart=/usr/lib/raytone-models/raytone-hotspot'])
        unit = (ROOT / 'systemd/raytone-hotspot-boot.service').read_text().splitlines()
        self.assertIn('After=NetworkManager.service', unit)
        self.assertIn('Type=exec', unit)
        self.assertIn('Restart=no', unit)
        self.assertIn('RemainAfterExit=yes', unit)
        self.assertIn('ExecStart=/usr/lib/raytone-models/raytone-hotspot-boot', unit)
        self.assertIn('WantedBy=multi-user.target', unit)

    def test_package_only_changes_boot_links(self):
        hooks = (ROOT / 'packaging/raytone-models.install').read_text()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # Redirect all legacy paths, including destructive cleanup, to the fixture.
            for prefix in ['/etc/', '/usr/local/', '/usr/lib/raytone-models/', '/var/lib/']:
                hooks = hooks.replace(prefix, directory + prefix)
            unit = root / 'etc/systemd/system/raytone-hotspot.service'
            unit.parent.mkdir(parents=True)
            link = unit.parent / 'multi-user.target.wants' / unit.name
            link.parent.mkdir()

            def run(action):
                script = 'systemctl() { echo "$@"; }\nvercmp() { echo 0; }\n' + hooks
                result = subprocess.run(['bash', '-ec', script + '\n' + action],
                                        capture_output=True, text=True, check=True)
                return result.stdout.strip()

            self.assertEqual(run('post_install'), '--root=/ enable raytone-hotspot-boot.service')
            self.assertEqual(run('post_upgrade 0.2.0 0.2.0beta4-1'), '')
            link.symlink_to(unit)
            self.assertEqual(run('post_upgrade 0.2.0 0.2.0beta4-1'),
                             '--root=/ enable raytone-hotspot-boot.service')
            self.assertFalse(link.is_symlink())
            boot_link = link.with_name('raytone-hotspot-boot.service')
            boot_link.symlink_to('/usr/lib/systemd/system/raytone-hotspot-boot.service')
            self.assertEqual(run('post_upgrade 0.2.1 0.2.0'), '--root=/ enable raytone-hotspot-boot.service')
            self.assertEqual(run('pre_remove'), '--root=/ disable raytone-hotspot-boot.service')
            unit.write_text('local customization')
            self.assertEqual(run('post_install'), '')
            self.assertEqual(unit.read_text(), 'local customization')


if __name__ == '__main__':
    unittest.main()
