import os
from pathlib import Path
import runpy

from PySide6.QtCore import QObject, QStandardPaths, Qt, QUrl, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtTest import QTest

import check_ui


def visible(item):
    if item.isVisible():
        yield item
        for child in item.childItems():
            yield from visible(child)


def check(view):
    QTest.qWait(350)
    main = view.property('page')
    def find(name):
        return next(item for item in visible(view.contentItem()) if item.objectName() == name)

    tile = find('scene-all')
    switch = find('sceneSwitch-all')

    def state():
        return main.mobileRequest({'op': 'state'}).toVariant()['sceneLoad']

    def click(item):
        center = item.mapToScene(item.boundingRect().center()).toPoint()
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, center)
        QTest.qWait(180)

    for scene in ('daily', 'code', 'media', 'kb', 'all'):
        click(find('scene-' + scene))
        assert find('sceneDetails').property('sceneId') == scene
        assert main.mobileRequest({'op': 'state'}).toVariant()['scenePreview'] == scene
        assert state() is None and switch.property('checked')
    reply = main.mobileRequest({'op': 'page', 'page': 'recipes', 'scenePreview': 'daily'}).toVariant()
    assert reply['scenePreview'] == 'daily' and find('sceneDetails').property('sceneId') == 'daily'

    opened = []

    class Browser(QObject):
        @Slot(QUrl)
        def capture(self, url):
            opened.append(url.toString())

    browser = Browser()
    QDesktopServices.setUrlHandler('https', browser, 'capture')
    try:
        benchmark = find('openBenchmark')
        banner = find('quickStartBanner')
        def right_edge(item):
            return item.mapToScene(item.boundingRect().topRight()).x()

        assert abs(right_edge(benchmark) - right_edge(banner)) < 1
        assert benchmark.property('text') == '性能评测'
        assert not any(item.objectName() == 'showRecipes' for item in visible(view.contentItem()))
        click(benchmark)
        assert opened == ['https://benchmark.raytone.com/']
        assert main.property('current') == 0 and find('sceneDetails').property('sceneId') == 'daily'
    finally:
        QDesktopServices.unsetUrlHandler('https')

    assert state() is None and switch.property('checked')
    click(switch)
    load = state()
    assert load['id'] == 'all' and load['stop'] and load['stopping']
    items = list(visible(view.contentItem()))
    assert sum(item.property('text') == '关闭中' for item in items) == 2
    assert any(item.property('text') == '关闭中' for item in visible(tile))
    assert not any(item.property('text') == '%' or item.property('timeText') for item in items)
    QTest.qWait(900)
    assert state() is None and switch.isEnabled() and not switch.property('checked')
    click(find('scene-daily'))
    assert state() is None and find('sceneDetails').property('sceneId') == 'daily'
    click(switch)
    load = state()
    assert not load['stop'] and not load['stopping']
    assert any(':' in (item.property('timeText') or '') for item in visible(tile))
    assert any(item.property('text') == '%' for item in visible(view.contentItem()))
    assert not any(item.property('text') == '关闭中' for item in visible(view.contentItem()))
    print('Quick start shutdown and restart passed')


if __name__ == '__main__':
    QStandardPaths.setTestModeEnabled(True)
    check_ui.check = check
    os.environ.update(CHECK_UI='1', PREVIEW_LANGUAGE='zh-CN', RAYTONE_DEMO='', RAYTONE_CHAT_TOKEN='')
    runpy.run_path(str(Path(__file__).with_name('preview.py')))
