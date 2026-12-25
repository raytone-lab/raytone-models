#!/usr/bin/python3 -I
"""Use the bundled reverse mark for the Raytone Models action in Omarchy 4.6.2."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile

MENU = Path("/usr/share/omarchy/shell/plugins/menu/Menu.qml")
LOGO = Path("/usr/share/raytone-models/app/brand/raytone-symbol-reverse.svg")
STOCK = "91904f29dc94ed226506883ea9430c9fc0ac9cfd4b0e0e4eb676f649675e5c0e"

# This menu uses plain text for action icons. Reuse its existing Image and
# positioning without turning the action into an app or reading arbitrary URLs.
EDITS = (
    ('readonly property bool hasIcon: row.icon.length > 0 || row.isApp',
     'readonly property bool raytoneModels: row.itemId === "raytone-models"\n'
     '              readonly property bool hasIcon: row.icon.length > 0 || row.isApp || row.raytoneModels'),
    ('text: row.altVariant ? row.altVariant.icon : row.icon',
     'text: row.raytoneModels ? "" : (row.altVariant ? row.altVariant.icon : row.icon)'),
    ('visible: row.isApp\n', 'visible: row.isApp || row.raytoneModels\n'),
    ('source: row.isApp && root.appLibrary ? root.appLibrary.iconSource(row.appIcon) : ""',
     f'source: row.raytoneModels ? "{LOGO.as_uri()}"\n'
     '                        : (row.isApp && root.appLibrary ? root.appLibrary.iconSource(row.appIcon) : "")'),
)


def update(menu, restore=False):
    if menu.is_symlink() or not menu.is_file():
        return
    original = menu.read_bytes()
    changed = original
    for before, after in EDITS:
        old, new = (after, before) if restore else (before, after)
        if changed.count(old.encode()) != 1:
            return
        changed = changed.replace(old.encode(), new.encode())
    # Reversing our edits must reproduce the exact upstream file. Leave local
    # changes, other branding packages and unknown menu versions untouched.
    if hashlib.sha256(changed if restore else original).hexdigest() != STOCK:
        print("Preserving customized or unsupported Omarchy menu.", file=sys.stderr)
        return
    with tempfile.NamedTemporaryFile(dir=menu.parent, delete=False) as tmp:
        try:
            tmp.write(changed)
            tmp.flush()
            os.fchmod(tmp.fileno(), menu.stat().st_mode & 0o777)
            if not menu.is_symlink() and menu.read_bytes() == original:
                os.replace(tmp.name, menu)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["restore"]:
        update(MENU, restore=True)
    elif len(sys.argv) == 1 and LOGO.is_file():
        update(MENU)
