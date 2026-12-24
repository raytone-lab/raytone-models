import os
from pathlib import Path
import runpy

from PySide6.QtCore import QObject, QStandardPaths
from PySide6.QtTest import QTest

import check_ui


def check(view):
    main = view.property('page')
    main.setProperty('current', 3)
    QTest.qWait(350)
    backend = main.property('backend')
    models = backend.property('instances').toVariant()
    current = dict(next(model for model in models if model.get('current')), engine='vllm', chat=True)

    def find(name):
        return view.findChild(QObject, name)

    def bottom(item):
        return item.mapToScene(item.boundingRect().bottomRight()).y()

    def check_edges(listing):
        overflow = listing.property('contentHeight') - listing.height()
        for fraction in (0, 0.5, 1):
            listing.setProperty('contentY', listing.property('originY') + overflow * fraction)
            QTest.qWait(30)
            assert listing.property('fadeTop') == (overflow > 0 and fraction > 0)
            assert listing.property('fadeBottom') == (overflow > 0 and fraction < 1)

    tabs = find('runningTabs')
    for width, height, count in [(1920, 1024, 8), (1440, 800, 24), (1100, 740, 6), (1440, 900, 5), (1440, 900, 1)]:
        view.resize(width, height)
        tabs.selected.emit(0)
        entries = [dict(models[0], id=str(index), current=False) for index in range(count - 1)]
        backend.setProperty('instances', entries + [current])
        QTest.qWait(250)
        listing = find('runningModelList')
        assert listing.height() == min(count, 5) * 104 - 12
        resources = find('runningResources')
        start = bottom(resources)
        overflow = listing.property('contentHeight') - listing.height()
        assert (overflow > 0) == (count > 5)
        if width == 1920:
            assert bottom(find('runningRouter')) <= height
        check_edges(listing)
        assert bottom(resources) == start
        tabs.selected.emit(1)
        QTest.qWait(250)
        overview = find('monitorModelList')
        assert find('inferenceMonitor').property('tokens')
        assert overview.height() == min(count, 5) * 41 - 2
        assert overview.property('currentIndex') == count - 1
        assert overview.property('contentY') + overview.height() >= overview.property('contentHeight') - 1
        check_edges(overview)
        if width == 1920:
            assert bottom(find('monitorResources')) <= height
    print('Running layout passed')


if __name__ == '__main__':
    QStandardPaths.setTestModeEnabled(True)
    check_ui.check = check
    os.environ.update(CHECK_UI='1', PREVIEW_LANGUAGE='zh-CN', RAYTONE_DEMO='', RAYTONE_CHAT_TOKEN='')
    runpy.run_path(str(Path(__file__).with_name('preview.py')))
