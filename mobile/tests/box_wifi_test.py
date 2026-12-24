import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dev'))
import box_wifi as wifi


class HotspotScanTest(unittest.TestCase):
    def setUp(self):
        self.devices = ['wlo1:wifi:connected']
        self.cached = ['*:100:WPA2:Box']
        self.results = []
        self.requests = []
        self.blocked = set()

    def nm(self, *args):
        if args[0] == '--wait':
            self.assertEqual(args[2:6], ('device', 'wifi', 'rescan', 'ifname'))
            self.requests.append(args[-1])
            if args[-1] in self.blocked:
                raise subprocess.CalledProcessError(1, 'nmcli')
            return []
        if args[1] == 'TYPE,DEVICE,UUID':
            return ['802-11-wireless:wlo1:uuid']
        if args[1].startswith('802-11-wireless.mode'):
            return ['mode:ap', 'ssid:Box']
        if args[1] == 'DEVICE,TYPE,STATE':
            return self.devices
        if args[1].startswith('IP4.'):
            return []
        if args[2:5] == ('device', 'wifi', 'list'):
            return self.results.pop(0) if 'ifname' in args else self.cached
        self.fail(args)

    def scan(self, refresh=True):
        with patch.dict(os.environ, RAYTONE_INTERFACE='wlo1'), \
             patch.object(wifi, 'nm', self.nm), patch.object(wifi.time, 'sleep'):
            return wifi.status(refresh)

    def test_waits_for_delayed_results_without_leaving_hotspot(self):
        self.results = [self.cached, [], self.cached + [':44:WPA2:会场:5G', ':80:WPA2:会场:5G']]
        data = self.scan()
        self.assertTrue(data['direct'])
        self.assertEqual(data['ssid'], 'Box')
        self.assertEqual(data['networks'], [dict(signal=80, security='WPA2', ssid='会场:5G')])
        self.assertEqual(self.requests, ['wlo1'])

    def test_spare_radio_first(self):
        self.devices.append('usb0:wifi:disconnected')
        self.results = [[':62:WPA3:Hall']]
        self.assertEqual(self.scan()['scanState'], 'complete')
        self.assertEqual(self.requests, ['usb0'])

    def test_rejection_does_not_claim_no_networks(self):
        self.blocked.add('wlo1')
        self.assertEqual(self.scan()['scanState'], 'unavailable')
        self.cached.append(':72:WPA2:Hall')
        self.assertEqual(self.scan()['scanState'], 'cached')

    def test_hotspot_only_is_not_a_successful_scan(self):
        self.results = [self.cached] * 4
        self.assertEqual(self.scan()['scanState'], 'unavailable')

    def test_status_does_not_start_scan(self):
        self.assertTrue(self.scan(False)['direct'])
        self.assertEqual(self.requests, [])


if __name__ == '__main__':
    unittest.main()
