"""Run the desktop preview against an isolated Box H5 offline preview."""
import contextlib
import json
import os
from pathlib import Path
import runpy
import secrets
import selectors
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, build_opener, ProxyHandler

from PySide6.QtCore import QObject, Qt
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PREVIEW = Path(os.getenv('RAYTONE_DESKTOP_PREVIEW', HERE / 'preview.py')).resolve()
BOX = Path(os.environ['RAYTONE_H5_DIR']).resolve()
HTTP = build_opener(ProxyHandler({}))


@contextlib.contextmanager
def child(args, cwd, **kwargs):
    process = subprocess.Popen(args, cwd=cwd, **kwargs)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(4)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def state():
    request = Request('http://127.0.0.1:18761/api/chat/state', headers={
        'Authorization': 'Bearer ' + os.environ['RAYTONE_CHAT_TOKEN']})
    with HTTP.open(request, timeout=3) as response:
        return json.load(response)['current']


def visible(item):
    if item.isVisible():
        yield item
        for child_item in item.childItems():
            yield from visible(child_item)


def check(view):
    main = view.findChild(QObject, 'main')
    main.setProperty('current', 4)
    QTest.qWait(600)

    def click(label):
        button = next(item for item in visible(view.contentItem()) if item.property('text') == label and item.property('variant'))
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, button.mapToScene(button.boundingRect().center()).toPoint())
        QTest.qWait(350)

    with child(['node', str(HERE / 'h5-bridge.cjs')], ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as mobile, selectors.DefaultSelector() as selector:
        selector.register(mobile.stdout, selectors.EVENT_READ)

        def wait(label):
            deadline = time.monotonic() + 28
            while not selector.select(0):
                assert time.monotonic() < deadline, label
                QTest.qWait(50)
            actual = mobile.stdout.readline().decode().strip()
            assert actual == label, (label, actual)
            print('H5:', label, flush=True)
            QTest.qWait(130)

        wait('ready')
        field = view.findChild(QQuickItem, 'chatInput')
        field.forceActiveFocus()
        field.setProperty('text', '桌面提问')
        QTest.keyClick(view, Qt.Key_Return)
        mobile.stdin.write(b'next\n')
        mobile.stdin.flush()
        wait('context')
        wait('stream')
        assert any(item.property('text') == '手机追问' for item in visible(view.contentItem()))
        click('■')
        wait('stopped')
        assert state()['messages'][-1]['status'] == 'cancelled'
        click('视频')
        assert state()['mode'] == 'video'
        mobile.stdin.write(b'next\n')
        mobile.stdin.flush()
        wait('video')
        artifact = state()['messages'][-1]['artifact_id']
        assert any(item.property('filePath') == artifact for item in visible(view.contentItem()))
        assert mobile.wait(5) == 0
        check_inline_video(view, artifact)


def check_inline_video(view, artifact):
    for attempt in range(60):
        player = next((item for item in visible(view.contentItem()) if item.objectName() == 'chatPlayer'), None)
        if player and player.property('duration') > 0:
            break
        QTest.qWait(50)
    assert player and player.property('duration') > 0, 'Qt Multimedia could not load the generated video'
    assert player.property('source').toLocalFile().endswith(artifact + '.mp4')
    output = player.findChild(QQuickItem, 'chatVideoOutput')
    assert output.isVisible() and output.height() > 0
    center = output.mapToScene(output.boundingRect().center()).toPoint()
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, center)
    QTest.qWait(800)
    assert player.property('position') > 0, 'Inline playback did not start'
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, center)
    seek = player.findChild(QQuickItem, 'chatVideoSeek')
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, seek.mapToScene(seek.boundingRect().center()).toPoint())
    QTest.qWait(350)
    assert abs(player.property('position') - player.property('duration') / 2) < 300


if __name__ == '__main__':
    for port in (4180, 18761):
        with socket.socket() as probe:
            if probe.connect_ex(('127.0.0.1', port)) == 0:
                raise SystemExit(f'Port {port} in use; refusing to attach')
    sys.path.insert(0, str(PREVIEW.parent))
    import check_ui
    check_ui.check = check
    with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
        stack.enter_context(child(['node', 'dev/console.mjs', '--offline-preview'], BOX))
        os.environ.update(CHECK_UI='1', PREVIEW_LANGUAGE='zh-CN', RAYTONE_CHAT_TOKEN=secrets.token_hex(32), RAYTONE_CHAT_DIR=directory)
        service = stack.enter_context(child([sys.executable, '-m', 'raytone_models.chat_preview'], ROOT))
        for attempt in range(50):
            try:
                state()
                break
            except OSError:
                if service.poll() is not None or attempt == 49:
                    raise
                time.sleep(.1)
        runpy.run_path(str(PREVIEW))
