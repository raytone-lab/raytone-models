from PySide6.QtCore import Qt, QObject, QPoint
from PySide6.QtTest import QTest
from PySide6.QtQuick import QQuickItem


def check(view):
    main = view.findChild(QObject, 'main')
    settings = view.findChild(QObject, 'settingsDialog')
    QTest.qWait(600)

    def click(left, top, expected=None):
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, QPoint(left, top))
        QTest.qWait(350)
        if expected is not None:
            assert main.property('current') == expected, (left, top, main.property('current'), expected)

    def snap(name):
        view.grabWindow().scaledToWidth(960, Qt.SmoothTransformation).save('/tmp/' + name + '.png')

    for top, expected in [(242, 2), (357, 4), (242, 2), (140, 0)] * 3:
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, QPoint(92, top))
        QTest.qWait(50)
        assert main.property('current') == expected
    QTest.qWait(300)

    click(276, 294)
    snap('details')
    QTest.keyClick(view, Qt.Key_Escape)
    QTest.qWait(240)
    click(92, 242, 2)
    for left in [1107, 1035, 947] * 3:
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, QPoint(left, 116))
        QTest.qWait(55)
    click(1107, 116)
    click(391, 116)
    QTest.keyClick(view, Qt.Key_W)
    QTest.keyClick(view, Qt.Key_A)
    QTest.keyClick(view, Qt.Key_N)
    QTest.keyClick(view, Qt.Key_Return)
    QTest.qWait(250)
    snap('filtered')
    click(98, 357, 4)
    main.property('backend').resetScene(False)
    QTest.qWait(350)
    click(787, 701)
    QTest.keyClick(view, Qt.Key_B)
    def find_models_chip(item):
        if item.isVisible() and item.property('symbolName') == 'models':
            return item
        for child in item.childItems():
            chip = find_models_chip(child)
            if chip is not None:
                return chip

    chip = find_models_chip(view.contentItem())
    assert chip is not None
    center = chip.mapToScene(chip.boundingRect().center()).toPoint()
    click(center.x(), center.y(), 1)
    click(95, 360, 4)
    snap('draft')
    settings_button = view.findChild(QQuickItem, 'settingsGlyph')
    center = settings_button.mapToScene(settings_button.boundingRect().center()).toPoint()
    click(center.x(), center.y())
    assert settings.property('visible')
    snap('settings')
    selector = view.findChild(QQuickItem, 'languageSelector')
    point = selector.mapToScene(selector.boundingRect().center()).toPoint()
    click(point.x(), point.y())
    snap('language')
    QTest.keyClick(view, Qt.Key_Escape)
    QTest.qWait(220)
    QTest.keyClick(view, Qt.Key_Escape)
    QTest.qWait(220)
    assert not settings.property('visible')
    view.resize(820, 630)
    QTest.qWait(300)
    click(34, 89, 0)
    snap('compact')
    print('Navigation and dialogs passed')
