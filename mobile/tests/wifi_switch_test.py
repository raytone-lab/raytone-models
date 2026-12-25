"""Run with system python and libnm; never enable a radio or alter saved profiles."""
from pathlib import Path
from unittest.mock import patch, Mock, call
import tempfile
import unittest
import sys
import json
import io

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dev'))
import wifi_switch as w


class SwitchTest(unittest.TestCase):
    def run_transfer(self, fail=False, managed=False, address='192.168.1.5/24', save=True):
        data=dict(device='test',ssid='Network',password='test-only',security='wpa-psk',
                  alias='test.local',proof='proof',ticket='ticket',origin='http://test')
        connection=Mock()
        connection.get_uuid.return_value='next'
        connection.commit_changes.return_value=save
        failure=fail or not address or not save
        with tempfile.TemporaryDirectory() as tmp, patch.object(w,'ROOT',Path(tmp)), \
             patch.object(w,'current',side_effect=['old','new-ap' if managed and fail else 'next','next']), \
             patch.object(w,'managed_hotspot',return_value=managed), \
             patch.object(w,'hotspot_service') as service, patch.object(w,'nm',return_value=[address]), \
             patch.object(w,'add_profile',return_value=connection), \
             patch.object(w,'activate') as activate, patch.object(w.time,'sleep'), \
             patch.object(sys,'stdout',io.StringIO()):
            if fail:activate.side_effect=[RuntimeError('wrong password'),None]
            if failure:
                with self.assertRaises(RuntimeError):w.switch(data)
            else:w.switch(data)
            state=json.loads((Path(tmp)/'state').read_text())
            self.assertNotIn('password',state)
            self.assertEqual(state['phase'],'restored' if failure else 'ready')
            if not failure:
                connection.commit_changes.assert_called_once_with(True,None)
                connection.delete.assert_not_called()
            else:
                connection.delete.assert_called_once()
                if managed:self.assertEqual(state['target'],'new-ap')
                else:activate.assert_called_with('test','old')
            expected=[call('stop'),call('start')] if failure else [call('stop')]
            self.assertEqual(service.call_args_list,expected if managed else [])

    def test_wrong_password(self):self.run_transfer(fail=True)
    def test_save_without_phone(self):self.run_transfer()
    def test_no_ipv4(self):self.run_transfer(address='')
    def test_failed_save(self):self.run_transfer(save=False)
    def test_stop_managed_ap(self):self.run_transfer(managed=True)
    def test_restart_managed_ap(self):self.run_transfer(managed=True,fail=True)

if __name__=='__main__':unittest.main()
