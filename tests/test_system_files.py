"""The files installed outside the package: the helper launcher, the engine unit and polkit."""
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
HELPER = "/usr/lib/raytone-models/raytone-models-helper"


class SystemFilesTests(unittest.TestCase):
    def test_the_launcher_is_isolated(self):
        first = (ROOT / "bin/raytone-models-helper").read_text().splitlines()[0]
        self.assertEqual(first, "#!/usr/bin/python3 -I")

    def test_the_unit_runs_the_helper_without_a_shell(self):
        unit = (ROOT / "systemd/raytone-engine@.service").read_text()
        self.assertIn(f"ExecStart={HELPER} run %i", unit)
        self.assertIn("Requires=docker.service", unit)
        # an engine that exits or fails leaves the registry (and the router, and the panel)
        self.assertIn(f"ExecStopPost={HELPER} unregister %i", unit)
        self.assertNotRegex(unit, r"(?m)^Exec\w*=.*(/bin/sh|bash|;|\||&&)")

    def test_the_app_opens_one_window(self):
        launcher = (ROOT / "bin/raytone-models-app").read_text()
        self.assertIn("pgrep -f", launcher)
        # Omarchy 4's Hyprland is configured in Lua, where dispatch takes a Lua expression; the
        # classic dispatcher stays as the fallback (seen on the Thor: "')' expected near ...")
        self.assertIn('hl.dsp.focus({ window = ', launcher)
        self.assertIn("focuswindow", launcher)
        self.assertIn('exec qs -p "$APP"', launcher)
        desktop = (ROOT / "packaging/raytone-models.desktop").read_text()
        self.assertIn("Exec=raytone-models-app", desktop)
        self.assertIn("Icon=raytone-models", desktop)

    def test_desktop_monitor_default_and_override(self):
        with tempfile.TemporaryDirectory() as directory:
            for name, command in (("pgrep", "exit 1"), ("qs", 'echo "$RAYTONE_MONITOR_OPEN"')):
                tool = pathlib.Path(directory) / name
                tool.write_text("#!/bin/sh\n" + command + "\n")
                tool.chmod(0o755)
            for override, expected in [(None, "1"), ("0", "0"), ("1", "1")]:
                env = {"PATH": directory + os.pathsep + os.defpath}
                if override is not None:
                    env["RAYTONE_MONITOR_OPEN"] = override
                result = subprocess.check_output(["bash", ROOT / "bin/raytone-models-app"],
                                                 env=env, text=True)
                self.assertEqual(result.strip(), expected)

    def test_the_window_declares_the_platform_close_shortcut(self):
        """Seen on the Thor: SUPER + W did nothing on this window while SUPER + Q closed it.
        Omarchy's raytone_actions["Close"] is chord("CTRL", "W"), which injects Ctrl+W into the
        focused app, and this window had no handler for it -- SUPER + Q works because it closes by
        window address and needs no cooperation from the app.

        This asserts the declaration, not the behaviour: whether the key arrives is between the
        compositor and Qt, and was checked by hand at the console. Plural "sequences" is part of
        what is asserted -- the singular form binds only the first of Close's sequences, which is
        Ctrl+W only as long as the keyboard scheme is the unix one."""
        shell = (ROOT / "app/shell.qml").read_text()
        # comments go first: the pattern is perfectly happy to match a commented-out block, and
        # that is exactly the shape a regression would take
        live = "\n".join(l for l in shell.splitlines() if not l.strip().startswith("//"))
        self.assertRegex(live, r"Shortcut\s*\{[^{}]*sequences:\s*\[[^\]]*StandardKey\.Close[^\]]*\]"
                               r"[^{}]*onActivated:\s*Qt\.quit\(\)[^{}]*\}")

    def test_the_apps_types_are_in_its_qmldir(self):
        # seen on the Thor, in a desktop session: with a qmldir, a folder exports only what it lists,
        # and the installed app failed with "MainView is not a type"
        listed = {l.split()[-1] for l in (ROOT / "app/qmldir").read_text().splitlines() if l.strip()}
        for qml in (ROOT / "app").glob("*.qml"):
            if qml.name != "shell.qml":
                self.assertIn(qml.name, listed)

    def test_the_package_installs_the_app(self):
        pkg = (ROOT / "packaging/PKGBUILD").read_text()
        for needle in ("usr/share/raytone-models/app", "raytone-models-app", "applications/raytone-models.desktop",
                       '"$src/app/brand/raytone-symbol-reverse.svg" "$pkgdir/usr/share/icons/hicolor/scalable/apps/raytone-models.svg"',
                       "quickshell", "wl-clipboard"):
            self.assertIn(needle, pkg)
        self.assertNotIn("plugin/raytone.models", pkg)

    def test_the_package_can_build_engines_on_the_device(self):
        pkg = (ROOT / "packaging/PKGBUILD").read_text()
        for needle in ('"$src/engines" "$lib/engines"', "scripts/build-engine", "usr/bin/raytone-models-build-engine"):
            self.assertIn(needle, pkg)
        self.assertTrue((ROOT / "engines/comfyui/Dockerfile").exists())

    def test_new_core_modules_are_installed_by_the_package(self):
        # the platform gates ship with the rest of core/: the package installs core/*.py wholesale.
        # The PKGBUILD's own install commands run here against a throwaway pkgdir, and the
        # installed tree is imported with only the package on sys.path.
        import sys
        pkg = (ROOT / "packaging/PKGBUILD").read_text()
        self.assertIn('"$src"/core/*.py "$lib/core/"', pkg)
        self.assertTrue((ROOT / "core/platform.py").is_file())
        with tempfile.TemporaryDirectory() as d:
            pkgdir = pathlib.Path(d)
            lib = pkgdir / "usr/lib/raytone-models"
            subprocess.run(
                ["bash", "-eo", "pipefail", "-c",
                 'src="$1"; pkgdir="$2"; lib="$pkgdir/usr/lib/raytone-models"; '
                 'install -d "$lib/core"; install -m 0644 "$src"/core/*.py "$lib/core/"',
                 "_", str(ROOT), str(pkgdir)], check=True)
            installed = {p.name for p in (lib / "core").glob("*.py")}
            self.assertEqual(installed, {p.name for p in (ROOT / "core").glob("*.py")})
            self.assertIn("platform.py", installed)
            r = subprocess.run([sys.executable, "-I", "-c",
                                "import sys; sys.path.insert(0, sys.argv[1]); "
                                "import core.platform, core.delivery, core.helper, core.recipes, core.cli; print('ok')",
                                str(lib)], capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "ok"), r.stderr)

    def test_polkit_allows_the_helper_only(self):
        policy = (ROOT / "polkit/org.raytone.models.policy").read_text()
        self.assertIn(f'<annotate key="org.freedesktop.policykit.exec.path">{HELPER}</annotate>', policy)
        self.assertIn("<allow_any>no</allow_any>", policy)
        rules = (ROOT / "polkit/50-raytone-models.rules").read_text()
        cond = re.search(r"if \((.*)\) \{", rules).group(1)
        for part in ('action.id == "org.raytone.models.manage"', "subject.local", "subject.active",
                     'subject.isInGroup("wheel")'):
            self.assertIn(part, cond)


if __name__ == "__main__":
    unittest.main()
