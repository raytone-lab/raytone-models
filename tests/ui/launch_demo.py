"""Launch an isolated desktop and Box H5 demo, never the live console."""
import contextlib
import os
import secrets
import socket
import sys
import tempfile
import shutil
import time

from check_shared_chat import BOX, HERE, PREVIEW, ROOT, HTTP, child, state


def wait_for(process, probe):
    for attempt in range(60):
        try:
            probe()
            return
        except OSError:
            if process.poll() is not None or attempt == 59:
                raise
            time.sleep(.1)


if __name__ == '__main__':
    for port in (4180, 4181, 18761):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(('127.0.0.1', port))
    with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
        if os.getenv('RAYTONE_DEMO_RESTORE'):
            shutil.copytree(os.environ['RAYTONE_DEMO_RESTORE'], directory, dirs_exist_ok=True)
        offline = stack.enter_context(child(['node', 'dev/console.mjs', '--offline-preview'], BOX))
        wait_for(offline, lambda: HTTP.open('http://127.0.0.1:4180/api/state', timeout=2).close())
        os.environ.update(RAYTONE_CHAT_TOKEN=secrets.token_hex(32), RAYTONE_CHAT_DIR=directory,
                          PREVIEW_LANGUAGE='zh-CN', RAYTONE_DEMO='1')
        service = stack.enter_context(child([sys.executable, '-m', 'raytone_models.chat_preview'], ROOT))
        wait_for(service, state)
        bridge = stack.enter_context(child([sys.executable, str(HERE / 'box_demo.py')], ROOT))
        wait_for(bridge, lambda: HTTP.open('http://127.0.0.1:4181/api/state', timeout=2).close())
        print('http://127.0.0.1:4181/remote#history', flush=True)
        desktop = stack.enter_context(child([sys.executable, str(PREVIEW)], PREVIEW.parent))
        exit_code = desktop.wait()
        if exit_code:
            raise SystemExit(exit_code)
