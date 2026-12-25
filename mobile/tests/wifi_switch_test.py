"""Run with system python and libnm; never enable a radio or alter saved profiles."""
from pathlib import Path
from unittest.mock import patch, Mock
import tempfile
import unittest
import sys
import json
import io

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dev'))
import wifi_switch as w


class SwitchTest(unittest.TestCase):
    def run_transfer(self, confirm=False, fail=False):
        data=dict(device='test',ssid='Network',password='test-only',security='wpa-psk',
                  alias='test.local',proof='proof',ticket='ticket',origin='http://test')
        connection=Mock()
        connection.get_uuid.return_value='next'
        with tempfile.TemporaryDirectory() as tmp, patch.object(w,'ROOT',Path(tmp)), \
             patch.object(w,'current',side_effect=['old','next']), \
             patch.object(w,'add_profile',return_value=connection), \
             patch.object(w,'activate') as activate, patch.object(w.time,'sleep'), \
             patch.object(w.time,'monotonic',side_effect=[0,1 if confirm else 200]), \
             patch.object(sys,'stdout',io.StringIO()):
            if confirm:(Path(tmp)/'ticket').touch()
            if fail:activate.side_effect=[RuntimeError('wrong password'),None]
            if fail:
                with self.assertRaises(RuntimeError):w.switch(data)
            else:w.switch(data)
            state=json.loads((Path(tmp)/'state').read_text())
            self.assertNotIn('password',state)
            self.assertEqual(state['phase'],'saved' if confirm else 'restored')
            if confirm:
                connection.commit_changes.assert_called_once_with(True,None)
                connection.delete.assert_not_called()
            else:
                connection.commit_changes.assert_not_called()
                connection.delete.assert_called_once()
                activate.assert_called_with('test','old')

    def test_wrong_password(self):self.run_transfer(fail=True)
    def test_timeout(self):self.run_transfer()
    def test_confirm(self):self.run_transfer(confirm=True)

if __name__=='__main__':unittest.main()
