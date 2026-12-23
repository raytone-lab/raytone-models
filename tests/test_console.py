"""Non-destructive checks. Kubernetes and workspace operations are mocked."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
import tempfile
import unittest

from raytone_models import agents, cli, console as c, workspace as w


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.saved = Path(temp.name, "replicas.json")
        for obj in (w, c):
            self.replace(obj, "SAVED", self.saved)
        self.replace(c, "kubectl", Mock(side_effect=AssertionError("unexpected cluster write")))
        self.replace(w, "status", Mock(return_value="active"))
        self.replace(w, "_state", Mock(return_value="active"))
        self.replace(c, "api_ready", Mock(return_value=True))
        self.replace(w, "_ready", Mock(return_value=True))
        self.original = {key: ("uid-" + key, n % 3) for n, key in enumerate(c.OPTIONAL)}
        self.live = self.original.copy()
        self.inventory = c.inventory
        self.replace(c, "inventory", lambda: self.live.copy())
        self.replace(c, "optional_pods", Mock(return_value=[]))
        self.start, self.stop = Mock(), Mock()

    def replace(self, obj, prop, value):
        p = patch.object(obj, prop, value)
        p.start()
        self.addCleanup(p.stop)

    def scale(self, key, uid, before, after):
        self.assertEqual(self.live[key], (uid, before))
        self.live[key] = (uid, after)

    def manage(self, command):
        c.manage(command, self.start, self.stop)

    def test_minio_retention_and_required_services(self):
        def workload(key):
            ns, kind, name = key.split("/")
            return {"metadata": {"namespace": ns, "name": name, "uid": key},
                    "kind": kind, "spec": {"replicas": 1}}

        items = [workload(k) for k in c.OPTIONAL + c.CORE]
        with patch.object(c, "kubectl", side_effect=lambda *args: json.dumps({"items": items})):
            self.assertEqual(set(self.inventory()), set(c.OPTIONAL))
            store = items[c.OPTIONAL.index(c.STORE)]["spec"]
            store["persistentVolumeClaimRetentionPolicy"] = {"whenScaled": "Delete"}
            self.assertRaises(c.Error, self.inventory)
            store.clear()
            items.pop()
            self.assertRaises(c.Error, self.inventory)

    def test_scale_uses_preconditions_and_does_not_touch_matching_counts(self):
        c.kubectl.side_effect = None
        c.scale(c.STORE, "store-id", 1, 1)
        c.kubectl.assert_not_called()
        c.scale(c.STORE, "store-id", 1, 0)
        args = c.kubectl.call_args.args
        self.assertEqual(args[:5], ("-n", "infra", "patch", "statefulset", "minio"))
        self.assertEqual(json.loads(args[-1]), [
            {"op": "test", "path": "/metadata/uid", "value": "store-id"},
            {"op": "test", "path": "/spec/replicas", "value": 1},
            {"op": "replace", "path": "/spec/replicas", "value": 0},
        ])

    def test_off(self):
        w.status.return_value = "inactive"
        self.assertTrue(all(row['workspace_state'] == "inactive" for row in w.entries().values()))
        self.assertRaises(c.Error, self.manage, "start-console")
        self.start.assert_not_called()
        c.save(self.original)
        self.live = {key: (uid, 0) for key, (uid, _) in self.live.items()}
        self.manage("start-console")
        self.start.assert_called_once()
        self.assertTrue(self.saved.exists())

    def test_full_to_console_and_back(self):
        self.replace(c, "scale", self.scale)
        self.manage("stop-workspace")
        self.assertEqual(self.saved.stat().st_mode & 0o777, 0o600)
        self.assertFalse(any(count for _, count in self.live.values()))
        w._ready.side_effect = lambda path, _: not path.startswith("/workspace")
        rows = w.entries()
        self.assertFalse(rows["console"]["shared"])
        self.assertTrue(rows["console"]["web_ready"])
        self.assertEqual(rows["codesphere"]["workspace_state"], "inactive")
        self.manage("stop-console")
        self.assertEqual(self.stop.call_count, 2)
        self.manage("start-workspace")
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.live, self.original)
        self.start.assert_not_called()

    def test_recovery_after_failed_drain(self):
        self.replace(c, "scale", self.scale)
        self.replace(c, "drain", Mock(side_effect=c.Error("busy")))
        self.assertRaises(c.Error, self.manage, "stop-workspace")
        self.assertEqual(self.live, self.original)
        self.assertFalse(self.saved.exists())
        self.stop.assert_not_called()

    def test_full_is_protected_even_when_unhealthy(self):
        w._ready.return_value = False
        self.assertTrue(w.entries()["console"]["shared"])
        self.assertRaises(c.Error, self.manage, "stop-console")
        c.save(self.original)
        self.assertRaises(c.Error, self.manage, "stop-console")
        self.stop.assert_not_called()

    def test_replaced_workload(self):
        c.save(self.original)
        self.live[c.STORE] = ("different", 0)
        self.assertRaises(c.Error, c.restore)
        self.assertTrue(self.saved.exists())
        c.kubectl.assert_not_called()

    def test_stale_snapshot_does_not_authorize_console_shutdown(self):
        c.save(self.original)
        self.live = {key: (uid, 0) for key, (uid, _) in self.live.items()}
        self.live[c.STORE] = ("replaced", 0)
        self.assertRaises(c.Error, self.manage, "stop-console")
        self.stop.assert_not_called()
        self.assertTrue(self.saved.exists())

    def test_corrupt_snapshot_fails_before_any_scale(self):
        c.save(dict(self.original, **{c.STORE: []}))
        self.assertRaises(c.Error, c.restore)
        c.kubectl.assert_not_called()
        self.assertTrue(self.saved.exists())

    def test_avoid_unmanaged_pod(self):
        c.optional_pods.return_value = [{"metadata": {"namespace": "sandbox", "name": "other"}}]
        self.assertRaises(c.Error, c.drain)
        c.kubectl.assert_not_called()

    def test_both_web_entries(self):
        self.replace(w, "NODE_UNIT", Path(__file__))
        env = cli.Env(helper=Mock(), execvpe=Mock())
        self.assertTrue({"console", "codesphere"} <= agents.WEB_ONLY)
        for name, url in (("console", w.URL + "/console"), ("codesphere", w.URL)):
            cli.cmd_agent_web(SimpleNamespace(agent=name), env)
            self.assertEqual(env.execvpe.call_args.args[1], ["omarchy-launch-webapp", url])
        env.helper.assert_not_called()

    def test_promote_and_reopen(self):
        c.save(self.original)
        helper = Mock()
        w.ensure_ready(helper, console=True)
        helper.assert_not_called()
        w.ensure_ready(helper)
        helper.assert_called_once_with(["start-workspace"])


if __name__ == "__main__":
    unittest.main()
