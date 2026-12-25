import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dev'))
import box_wifi
import hotspot


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict(os.environ, XDG_RUNTIME_DIR=directory.name, RAYTONE_INTERFACE='wlo1')
        env.start()
        self.addCleanup(env.stop)
        self.connected = False
        self.protected = True
        self.activations = []
        mock = patch.object(hotspot, 'nm', self.command)
        mock.start()
        self.addCleanup(mock.stop)

    def command(self, *args):
        if args[1] == 'DEVICE,TYPE,STATE':
            return ['wlo1:wifi:connected' if self.connected else 'wlo1:wifi:disconnected']
        if args[1].startswith('802-11-wireless.mode'):
            return ['mode:ap', 'security:wpa-psk' if self.protected else 'security:--']
        if args[2:4] == ('connection', 'up'):
            self.activations.append(args[-3:])
            return []
        self.fail(args)

    def test_cache_survives_scan_rejection_and_expires(self):
        with patch.object(hotspot, 'wifi_list', return_value=[':70:WPA2:Hall']):
            hotspot.recover('wlo1', 'ap')
        self.assertEqual(self.activations, [('ap', 'ifname', 'wlo1')])
        self.assertFalse(box_wifi.prescan_results('other'))
        self.assertIn('Hall', box_wifi.prescan_results('wlo1'))
        saved = json.loads(box_wifi.prescan_path().read_text())
        with patch.object(box_wifi.time, 'time', return_value=saved['at'] + 600):
            self.assertFalse(box_wifi.prescan_results('wlo1'))

    def test_failed_prescan_still_starts_hotspot(self):
        with patch.object(hotspot, 'wifi_list', side_effect=subprocess.TimeoutExpired('nmcli', 18)):
            hotspot.recover('wlo1', 'ap')
        self.assertEqual(len(self.activations), 1)

    def test_never_interferes_with_pending_transfer(self):
        root = box_wifi.prescan_path().parent
        root.mkdir()
        with (root / 'lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            hotspot.recover('wlo1', 'ap')
        self.assertFalse(self.activations)

    def test_never_replaces_active_or_recovered_connection(self):
        self.connected = True
        hotspot.recover('wlo1', 'ap')
        self.connected = False
        def reconnect(*args, **kwargs):
            self.connected = True
            return []
        with patch.object(hotspot, 'wifi_list', side_effect=reconnect):
            hotspot.recover('wlo1', 'ap')
        self.assertFalse(self.activations)

    def test_rejects_open_hotspot(self):
        self.protected = False
        with self.assertRaises(RuntimeError):
            hotspot.recover('wlo1', 'ap')
        self.assertFalse(self.activations)


if __name__ == '__main__':
    unittest.main()
