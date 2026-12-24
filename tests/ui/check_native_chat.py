import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

from PySide6.QtCore import QCoreApplication, QStandardPaths
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

import check_ui


def video_players(item):
    if item.objectName() == 'chatPlayer':
        yield item
    for child in item.childItems():
        yield from video_players(child)


def check(view):
    field = view.findChild(QQuickItem, 'chatInput')
    context = QQmlEngine.contextForObject(field)
    main = view.property('page')

    def evaluate(source):
        expression = QQmlExpression(context, field, source)
        result, _ = expression.evaluate()
        assert not expression.hasError(), expression.error().toString()
        return result

    def action(order, **fields):
        snapshot = main.mobileRequest({'op': 'state'}).toVariant()['chat']
        command = dict(writer='phone', order=order, request_id=f'phone-{order}', epoch=snapshot['epoch'],
                       session_id=snapshot['current']['id'], version=snapshot['version'])
        command.update(fields)
        return main.mobileRequest({'op': 'chat', 'command': command}).toVariant().get('error')

    def wait_until(condition, timeout=500):
        for _ in range(timeout // 25):
            QTest.qWait(25)
            if evaluate(condition):
                return
        raise AssertionError(condition)

    evaluate('autosave.stop(); page.restoring = true; input.forceActiveFocus()')
    for number in (0, 10):
        evaluate('page.videoMode = ' + ('true' if number else 'false'))
        for order, (content, offset) in enumerate([('你好', 2), ('你好😀', 4), ('你们好😀', 2), ('你好😀', 1)], 1):
            assert not action(number + order, op='draft', content=content)
            assert field.property('text') == content
            assert field.property('cursorPosition') == offset
        assert not action(number + 5, op='draft', content='你好😀', selectionStart=0, selectionEnd=2)
        assert field.property('selectedText') == '你好'
        assert not action(number + 6, op='draft', content='你好😀')
        assert field.property('selectedText') == '你好'
        assert action(number + 1, op='draft', content='旧内容')
        assert field.property('text') == '你好😀'
        evaluate('input.clear()')

    assert evaluate('page.mobileSnapshot().options.size.join(",")') == '480p,768p'
    assert not action(17, op='configure', options={'size': '768p', 'seconds': 10})
    assert evaluate('video.options().size === "768p" && video.options().duration === 1')
    assert not action(18, op='configure', options={'seconds': 5})
    assert evaluate('page.mobileSnapshot().current.options.size === "768p" && video.options().duration === 0')
    assert action(19, op='configure', options={'size': '1080p', 'seconds': 10})
    assert evaluate('video.options().size === "768p" && video.options().duration === 0')

    previous = evaluate('page.mobileVersion')
    evaluate('page.restoring = false; input.insert(0, "本地"); autosave.stop(); page.dirty = false; page.restoring = true')
    assert action(19, op='draft', content='过期草稿', version=previous)
    assert field.property('text') == '本地'
    QTest.qWait(50)
    QCoreApplication.sendEvent(field, QInputMethodEvent('pin', []))
    assert field.property('inputMethodComposing')
    assert action(20, op='draft', content='远端')
    assert field.property('text') == '本地'
    QCoreApplication.sendEvent(field, QInputMethodEvent('', []))
    assert field.hasActiveFocus()

    evaluate('page.videoMode = false; input.clear(); page.restoring = false')
    assert not action(21, op='send', content='测试长回复')
    evaluate('page.backend.chatDelta("逐行生成的长回复。\\n".repeat(65))')
    QTest.qWait(500)
    assert evaluate('list.contentHeight > list.height && list.atYEnd')
    for _ in range(3):
        evaluate('page.backend.chatDelta("新的回复行。\\n".repeat(4))')
        QTest.qWait(50)
        wait_until('list.atYEnd')
        assert evaluate('list.itemAtIndex(list.count - 1).y + list.itemAtIndex(list.count - 1).height <= '
                        'list.contentY + list.height + 1')
    evaluate('page.backend.stopChat()')
    QTest.qWait(220)
    assert evaluate('list.atYEnd'), 'Final message actions fell below the viewport'
    evaluate('list.flick(0, 1400)')
    QTest.qWait(120)
    wait_until('!list.moving', 1500)
    assert evaluate('!list.atYEnd && !list.following')
    evaluate('list.positionViewAtBeginning()')
    assert not action(22, op='send', content='继续回答')
    QTest.qWait(250)
    assert evaluate('list.atYEnd'), 'A mobile send must bring the latest turn into view'
    evaluate('page.backend.stopChat(); page.restoring = true; messages.clear()')

    with tempfile.TemporaryDirectory() as folder:
        folder = str(Path(folder).resolve())
        directory = Path(folder) / 'Videos' / 'Raytone'
        directory.mkdir(parents=True)
        paths = [str(directory / f'{name}.mp4') for name in ('first', 'second')]
        for path in paths:
            subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=size=160x90:duration=8', path], check=True)
            evaluate('messages.append({role:"video",content:"Done",edited:false,author:"Test",filePath:' + json.dumps(path) + '})')
        helper = Path(__file__).resolve().parents[2] / 'app/video_artifacts.py'
        artifacts = json.loads(subprocess.check_output(['python3', helper, *paths, '/unknown.mp4'], env=dict(os.environ, HOME=folder)))
        assert artifacts == {path: hashlib.sha256(str(Path(path).resolve()).encode()).hexdigest() for path in paths}
        evaluate('page.backend.videoArtifacts = ' + json.dumps(artifacts))
        first_id, second_id = (artifacts[path] for path in paths)
        QTest.qWait(800)
        players = {player.property('artifact'): player for player in video_players(view.contentItem())}
        assert len(players) == 2, players
        first, second = players[first_id], players[second_id]
        assert not action(1, op='playback', artifact_id=first_id, playing=True, position_ms=500)
        QTest.qWait(250)
        assert first.property('playing') and not second.property('playing')
        assert not action(2, op='playback', artifact_id=first_id, playing=False, position_ms=2000)
        QTest.qWait(200)
        assert not first.property('playing') and abs(first.property('position') - 2000) < 100
        assert not action(1, op='playback', artifact_id=first_id, playing=True, position_ms=0)
        assert not first.property('playing')
        assert not action(3, op='playback', artifact_id=first_id, playing=True, position_ms=3000)
        second.toggle()
        QTest.qWait(200)
        assert second.property('playing') and not first.property('playing')
        assert main.mobileRequest({'op': 'state'}).toVariant()['chat']['playback']['artifact_id'] == second_id
        second.toggle()
        assert not evaluate('page.mobileSnapshot().playback.playing')
        assert action(4, op='playback', artifact_id='unknown', playing=True, position_ms=0)
        evaluate('messages.clear()')
    print('Native drafts and playback passed')


if __name__ == '__main__':
    QStandardPaths.setTestModeEnabled(True)
    check_ui.check = check
    os.environ.update(CHECK_UI='1', RAYTONE_DEMO='1', RAYTONE_CHAT_TOKEN='')
    runpy.run_path(str(Path(__file__).with_name('preview.py')))
