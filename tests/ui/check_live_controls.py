"""Use as RAYTONE_DESKTOP_PREVIEW with launch_demo.py and a video fixture."""
import os
import runpy

from PySide6.QtCore import Qt
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from check_shared_chat import ROOT, child, visible


def check(view):
    QTest.qWait(900)
    field = view.findChild(QQuickItem, 'chatInput')
    player = next(item for item in visible(view.contentItem()) if item.objectName() == 'chatPlayer')
    script = '''
    const {chromium} = require('playwright');
    const assert = require('node:assert/strict');
    (async () => {
      const browser = await chromium.launch();
      try {
        const page = await browser.newPage({viewport:{width:390,height:844},isMobile:true});
        page.setDefaultTimeout(5000);
        await page.goto('http://127.0.0.1:4181/remote#history');
        const question = page.locator('#question');
        await question.fill('手机未发送');
        await page.waitForFunction(() => document.querySelector('#question').value === '桌面未发送');
        await question.fill('');
        const video = page.locator('#history-items video').last();
        await video.evaluate(player => player.play());
        await page.waitForFunction(() => document.querySelector('#history-items video').currentTime > .8);
        await video.evaluate(player => player.pause());
        await video.evaluate(player => player.currentTime = 2.5);
        await page.waitForFunction(() => !document.querySelector('#history-items video').paused);
        assert.ok(await video.evaluate(player => player.currentTime >= 2.4));
      } finally { await browser.close(); }
    })().catch(error => {console.error(error); process.exitCode = 1});
    '''

    def wait(predicate, label):
        for attempt in range(160):
            if predicate():
                print(label, flush=True)
                return
            QTest.qWait(50)
        raise AssertionError((label, player.property('position'), player.property('playing')))

    with child(['node', '-e', script], ROOT) as mobile:
        wait(lambda: field.property('text') == '手机未发送', 'H5 draft → desktop')
        field.setProperty('text', '桌面未发送')
        wait(lambda: player.property('playing') and player.property('position') > 100, 'H5 play → desktop')
        wait(lambda: not player.property('playing') and abs(player.property('position')-2500) < 250, 'H5 pause + seek → desktop')
        assert field.property('text') == ''
        center = player.mapToScene(player.boundingRect().center()).toPoint()
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, center)
        wait(lambda: mobile.poll() is not None, 'desktop play → H5')
        assert mobile.returncode == 0


if __name__ == '__main__':
    import check_ui
    check_ui.check = check
    os.environ['CHECK_UI'] = '1'
    runpy.run_path(str(ROOT / 'tests/ui/preview.py'))
