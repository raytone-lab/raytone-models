"""Exercise the Omarchy icon change on a fixture, never the machine's shell."""
import hashlib
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
UPDATE = runpy.run_path(str(ROOT / "packaging/omarchy-menu-logo.py"))["update"]
ROW = b'''readonly property bool hasIcon: row.icon.length > 0 || row.isApp
text: row.altVariant ? row.altVariant.icon : row.icon
visible: row.isApp
source: row.isApp && root.appLibrary ? root.appLibrary.iconSource(row.appIcon) : ""
'''


class MenuLogoTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.menu = Path(directory) / "Menu.qml"
        self.menu.write_bytes(ROW)
        self.enterContext(patch.dict(UPDATE.__globals__, STOCK=hashlib.sha256(ROW).hexdigest()))

    def test_only_models_action_uses_existing_reverse_asset(self):
        UPDATE(self.menu)
        changed = self.menu.read_text()
        self.assertIn('row.itemId === "raytone-models"', changed)
        self.assertIn('row.raytoneModels ? "file:///usr/share/raytone-models/app/brand/raytone-symbol-reverse.svg"', changed)
        self.assertIn("root.appLibrary.iconSource(row.appIcon)", changed)
        asset = ET.parse(ROOT / "app/brand/raytone-symbol-reverse.svg")
        self.assertEqual({p.get("fill") for p in asset.findall(".//{*}path")}, {"#FFFFFF", "#DFAE39"})
        UPDATE(self.menu)
        self.assertEqual(self.menu.read_text(), changed)
        UPDATE(self.menu, restore=True)
        self.assertEqual(self.menu.read_bytes(), ROW)

    def test_preserves_local_edits_and_other_versions(self):
        UPDATE(self.menu)
        edited = self.menu.read_bytes() + b"// local\n"
        self.menu.write_bytes(edited)
        UPDATE(self.menu, restore=True)
        self.assertEqual(self.menu.read_bytes(), edited)
        for variant in [ROW + b"// new version\n", ROW * 2, b"custom menu"]:
            self.menu.write_bytes(variant)
            UPDATE(self.menu)
            self.assertEqual(self.menu.read_bytes(), variant)

    def test_skips_links(self):
        link = self.menu.with_name("link")
        link.symlink_to(self.menu)
        UPDATE(link)
        self.assertTrue(link.is_symlink())
        self.assertEqual(self.menu.read_bytes(), ROW)
