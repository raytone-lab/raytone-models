"""No real systemd, browser, or network required."""
import io
import tempfile
import pathlib
import subprocess
import unittest
from contextlib import redirect_stderr
from unittest.mock import Mock, call, patch

from raytone_models import cli, helper, workspace


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        log = patch.object(helper, "_workspace_log")
        self.log = log.start()
        self.addCleanup(log.stop)
        for module, name, relative in [(helper, "WORKSPACE_LOCK", "lock"), (helper, "TASKS", "tasks"),
                                       (workspace, "SAVED", "replicas.json"), (helper.console, "SAVED", "replicas.json"),
                                       (helper, "PODS", "pods"), (workspace, "SERVICE_GROUP", "system.slice/k3s.service")]:
            change = patch.object(module, name, self.root / relative)
            change.start()
            self.addCleanup(change.stop)

    def launch(self, env):
        with patch.object(workspace, "NODE_UNIT", pathlib.Path(__file__)):
            return cli.main(["agent-web", "codesphere"], env=env)

    def test_cold_launch_waits_for_frontend_and_api_without_early_dns(self):
        env = Mock()
        log = []
        env.helper.side_effect = lambda args: log.append(args)
        env.execvpe.side_effect = lambda file, args, environ: log.append(args)
        results = iter([False, True, True, False, True, True, True])

        def probe(path, deadline):
            log.append(path)
            return next(results)

        with patch.object(workspace, "_state", side_effect=["inactive", "activating", "active", "active", "active"]), \
                patch.object(workspace, "_ready", side_effect=probe), patch.object(workspace.time, "sleep"):
            self.assertEqual(self.launch(env), 0)
        env.page.assert_not_called()
        self.assertEqual(log, [["start-workspace"], "/health", *workspace.CHECKS, *workspace.CHECKS,
                               ["omarchy-launch-webapp", "https://raytone.lan"]])

    def test_warm_or_activating_does_not_restart(self):
        for states in (["active"], ["activating", "active"]):
            env = Mock()
            with patch.object(workspace, "_state", side_effect=states), patch.object(workspace, "_ready", return_value=True), \
                    patch.object(workspace.time, "sleep"):
                self.assertEqual(self.launch(env), 0)
            env.helper.assert_not_called()
            env.execvpe.assert_called_once()

    def test_refused_or_failed_start_never_opens_browser(self):
        for error in (SystemExit("denied"), None):
            env = Mock()
            env.helper.side_effect = error
            with patch.object(workspace, "_state", side_effect=["inactive", "failed"]), \
                    patch.object(workspace.time, "sleep"), redirect_stderr(io.StringIO()) as err:
                self.assertEqual(self.launch(env), 1)
            self.assertIn("denied" if error else "Could not start K3s", err.getvalue())
            env.execvpe.assert_not_called()

    def test_total_timeout_even_if_workspace_never_ready(self):
        env = Mock()
        with patch.object(workspace, "_state", return_value="active"), patch.object(workspace, "_ready", return_value=False), \
                patch.object(workspace.time, "monotonic", side_effect=[0, 1, 121]), redirect_stderr(io.StringIO()) as err:
            self.assertEqual(self.launch(env), 1)
        self.assertIn("timed out", err.getvalue())
        env.execvpe.assert_not_called()

    def test_probe_bounds_dns_bypasses_proxies_and_checks_tls(self):
        with patch.object(workspace.time, "monotonic", return_value=10), patch.object(subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "503")
            self.assertFalse(workspace._ready("/health", 12))
            self.assertIn("raytone.lan:443:127.0.0.1", run.call_args.args[0])
            self.assertEqual(run.call_args.kwargs["timeout"], 2)
            run.side_effect = subprocess.TimeoutExpired("curl", 3)
            self.assertFalse(workspace._ready("/workspace/", 30))
            args = run.call_args.args[0]
            self.assertNotIn("--resolve", args)
            self.assertIn("--noproxy", args)
            self.assertNotIn("--insecure", args)
            run.side_effect = None
            run.return_value = subprocess.CompletedProcess([], 0, "200")
            self.assertTrue(workspace._ready("/workspace/", 30))

    def test_workspace_requires_live_api_but_no_login(self):
        with patch.object(subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "401")
            self.assertTrue(workspace._ready("/workspace/api/auth/me", float("inf")))
            self.assertFalse(workspace._ready("/health", float("inf")))
            run.return_value = subprocess.CompletedProcess([], 0, "502")
            self.assertFalse(workspace._ready("/workspace/api/auth/me", float("inf")))
            run.return_value = subprocess.CompletedProcess([], 60, "000")
            with self.assertRaisesRegex(SystemExit, "certificate"):
                workspace._ready("/health", float("inf"))

    def test_helper_can_only_start_the_local_unit_and_never_enables_it(self):
        with patch.object(workspace, "_state", return_value="inactive"), \
                patch.object(helper, "_systemctl") as systemctl, redirect_stderr(io.StringIO()):
            with patch.object(workspace, "NODE_UNIT", pathlib.Path("/nonexistent/raytone-test-node")):
                self.assertEqual(helper.main(["start-workspace"]), 1)
            with patch.object(workspace, "NODE_UNIT", pathlib.Path(__file__)):
                with self.assertRaises(SystemExit):
                    helper.main(["start-workspace", "other.service"])
                self.assertEqual(helper.main(["start-workspace"]), 0)
        self.assertEqual(systemctl.call_args_list, [call(["--no-block", "start", "k3s.service"])])


    def test_local_state_does_not_claim_a_connected_adapter(self):
        with patch.object(workspace, "NODE_UNIT", pathlib.Path(__file__)), \
                patch.object(workspace, "_state", return_value="active"), \
                patch.object(workspace, "_ready", return_value=True), patch("raytone_models.cli._print") as output:
            self.assertEqual(cli.main(["agents", "--json"], env=cli.Env(home=self.root, state=self.root)), 0)
            row = next(r for r in output.call_args.args[0] if r["id"] == "codesphere")
            self.assertEqual(row["workspace_state"], "active")
            self.assertFalse(row["connected"])

    def test_residual_and_unknown_are_not_off(self):
        with patch.object(workspace, "_state", return_value="inactive"):
            self.assertEqual(workspace.status(), "inactive")
            workspace.SERVICE_GROUP.mkdir(parents=True)
            (workspace.SERVICE_GROUP / "cgroup.events").write_text("populated 1\nfrozen 0\n")
            self.assertEqual(workspace.status(), "residual")
        with patch.object(workspace, "_state", side_effect=SystemExit("unavailable")):
            self.assertEqual(workspace.status(), "unknown")

    def test_stop_needs_confirmation_and_local_node(self):
        env = Mock()
        with redirect_stderr(io.StringIO()), patch.object(helper, "_systemctl") as ctl:
            with self.assertRaises(SystemExit):
                cli.main(["workspace-stop"], env=env)
            with self.assertRaises(SystemExit):
                helper.main(["stop-workspace"])
            with self.assertRaises(SystemExit):
                helper.main(["stop-workspace", "--confirm", "other.service"])
            with patch.object(workspace, "NODE_UNIT", self.root / "missing"):
                self.assertEqual(cli.main(["workspace-stop", "--confirm"], env=env), 1)
                self.assertEqual(helper.main(["stop-workspace", "--confirm"]), 1)
            env.helper.assert_not_called()
            ctl.assert_not_called()
            with patch.object(workspace, "NODE_UNIT", pathlib.Path(__file__)):
                self.assertEqual(cli.main(["workspace-stop", "--confirm"], env=env), 0)
                env.helper.assert_called_once_with(["stop-workspace", "--confirm"])
                env.helper.side_effect = SystemExit("denied")
                self.assertEqual(cli.main(["workspace-stop", "--confirm"], env=env), 1)

    def add_scope(self, char, *, local=True, populated=True):
        name = char * 64
        group = helper.PODS / "pod" / ("cri-containerd-" + name + ".scope")
        group.mkdir(parents=True)
        if local:
            (helper.TASKS / name).mkdir(parents=True)
        self.set_populated(group, populated)
        return group

    @staticmethod
    def set_populated(group, populated):
        (group / "cgroup.events").write_text(f"populated {int(populated)}\nfrozen 0\n")

    def prepare_shutdown(self):
        (self.root / "cgroup.controllers").touch()
        workspace.SERVICE_GROUP.mkdir(parents=True)
        self.set_populated(workspace.SERVICE_GROUP, True)
        kill = workspace.SERVICE_GROUP / "cgroup.kill"
        kill.touch()
        return kill

    def test_skip_empty_gvisor_and_nonlocal_groups_then_release_shims(self):
        kill = self.prepare_shutdown()
        local = self.add_scope("a")
        self.add_scope("b", populated=False)
        other = self.add_scope("c", local=False)
        self.add_scope("x")

        def run(cmd, **kwargs):
            if cmd[-1] != "k3s.service":
                self.set_populated(local, False)
            return subprocess.CompletedProcess(cmd, 0)

        with patch.object(workspace, "_state", side_effect=["active", "inactive", "inactive", "inactive"]), \
                patch.object(subprocess, "run", side_effect=run) as ctl, \
                patch.object(helper.time, "sleep", side_effect=lambda _: self.set_populated(workspace.SERVICE_GROUP, False)):
            helper._stop_workspace()
        self.assertEqual([c.args[0] for c in ctl.call_args_list], [
            ["/usr/bin/systemctl", "stop", "k3s.service"], ["/usr/bin/systemctl", "stop", local.name]])
        self.assertTrue(workspace.populated(other))
        self.assertEqual(kill.read_text(), "1")

    def test_batch_rejected_after_scope_disappears_retry_only_remaining(self):
        kill = self.prepare_shutdown()
        gone, b, c = [self.add_scope(x) for x in "abc"]

        def run(cmd, **kwargs):
            if "--no-block" not in cmd:
                (gone / "cgroup.events").unlink()
                gone.rmdir()
                return subprocess.CompletedProcess(cmd, 5, stderr="Failed to enqueue jobs: Unit not loaded")
            self.set_populated(b if cmd[-1] == b.name else c, False)
            return subprocess.CompletedProcess(cmd, 0)

        with patch.object(workspace, "_state", return_value="inactive"), \
                patch.object(subprocess, "run", side_effect=run) as ctl, \
                patch.object(helper.time, "sleep", side_effect=lambda _: self.set_populated(workspace.SERVICE_GROUP, False)):
            helper._stop_workspace()
        self.assertEqual([c.args[0][2:] for c in ctl.call_args_list], [
            [gone.name, b.name, c.name], ["--no-block", b.name], ["--no-block", c.name]])
        self.assertIn("Failed to enqueue jobs", str(self.log.call_args_list))
        self.assertEqual(kill.read_text(), "1")

    def test_stop_on_an_already_stopped_machine_is_idempotent(self):
        (self.root / "cgroup.controllers").touch()
        self.add_scope("a", populated=False)
        with patch.object(workspace, "_state", return_value="inactive"), patch.object(subprocess, "run") as ctl:
            helper._stop_workspace()
        ctl.assert_not_called()

    def test_new_service_or_unidentified_runtime_prevents_cleanup(self):
        kill = self.prepare_shutdown()
        with patch.object(workspace, "_state", return_value="active"), patch.object(subprocess, "run") as ctl:
            with self.assertRaisesRegex(helper.HelperError, "identify"):
                helper._stop_workspace()
            ctl.assert_not_called()
        self.add_scope("a", populated=False)
        with patch.object(workspace, "_state", side_effect=["inactive", "inactive", "active"]):
            with self.assertRaisesRegex(helper.HelperError, "restarted"):
                helper._stop_workspace()
        self.assertEqual(kill.read_text(), "")

    def test_late_scope_prevents_runtime_cleanup_even_after_successful_batch(self):
        kill = self.prepare_shutdown()
        first = self.add_scope("a")

        def run(cmd, **kwargs):
            self.set_populated(first, False)
            self.add_scope("b")
            return subprocess.CompletedProcess(cmd, 0)

        with patch.object(workspace, "_state", return_value="inactive"), \
                patch.object(subprocess, "run", side_effect=run):
            with self.assertRaisesRegex(helper.HelperError, "still running"):
                helper._stop_workspace()
        self.assertEqual(kill.read_text(), "")

    def test_surviving_scope_after_timeout_does_not_kill_shims(self):
        kill = self.prepare_shutdown()
        self.add_scope("a")
        with patch.object(workspace, "_state", return_value="inactive"), \
                patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("systemctl", 60)), \
                patch.object(helper.time, "sleep"):
            with self.assertRaisesRegex(helper.HelperError, "still running"):
                helper._stop_workspace()
        self.assertIn("timed out", str(self.log.call_args_list))
        self.assertEqual(kill.read_text(), "")

    def test_failed_service_stop_does_not_stop_containers(self):
        kill = self.prepare_shutdown()
        self.add_scope("a")
        with patch.object(workspace, "_state", return_value="active"), \
                patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1, stderr="denied")) as run:
            with self.assertRaisesRegex(helper.HelperError, "k3s.service"):
                helper._stop_workspace()
            self.assertEqual(run.call_count, 1)
        self.assertEqual(kill.read_text(), "")

    def test_stop_errors_reach_the_ui(self):
        env = Mock()
        reason = "Some K3s containers are still running. Check the helper log."
        env.helper.side_effect = SystemExit('warning\n{"error": "' + reason + '"}')
        with patch.object(workspace, "NODE_UNIT", pathlib.Path(__file__)), redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(cli.main(["workspace-stop", "--confirm"], env=env), 1)
        self.assertEqual(errors.getvalue().strip(), "raytone-models: " + reason)
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 126, stderr="cancelled")):
            with self.assertRaisesRegex(SystemExit, "not authorized"):
                cli._pkexec(["stop-workspace", "--confirm"])
