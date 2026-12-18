import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QObject, QFileSystemWatcher, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from shiboken6 import delete

repo = Path(__file__).resolve().parents[2]
app = QGuiApplication([])
QQuickStyle.setStyle('Basic')
app.setApplicationName('Raytone Preview')


def prepare(ui):
    shutil.copytree(repo / 'app', ui)
    shutil.copyfile(repo / 'tests/ui/FixtureBackend.qml', ui / 'Backend.qml')
    agents = json.loads(subprocess.check_output([sys.executable, repo / 'bin/raytone-models', 'agents', '--json']))
    recipes = []
    for recipe in sorted((repo / 'recipes').glob('*.json')):
        data = json.loads(recipe.read_text())
        recipes.append(dict(data, **data['requires'], state='missing', running=False, conflicts=[]))
    for path in [ui / 'Backend.qml', ui / 'Theme.qml', ui / 'pages/VideoPage.qml']:
        source = re.sub(r'^import Quickshell.*$|^ +FileView .*$', '', path.read_text(), flags=re.M)
        source = re.sub(r'Quickshell.env\(.*?\)', '""', source)
        source = re.sub(r'\w+File.text\(\)', "'null'", source).replace("parse('null').recipes", '[]')
        source = source.replace('property var recipes: [] || []', 'property var recipes: ' + json.dumps(recipes))
        source = source.replace("property var agents: parse('null') || []", 'property var agents: ' + json.dumps(agents))
        source = source.replace('function launchAgent(c) {}', 'function launchAgent(c) {}\n    function launchWeb(agent) {}')
        path.write_text(source.split('readonly property FileView')[0] + ('}' if path.name == 'Theme.qml' else ''))
    if os.getenv('PREVIEW_LANGUAGE') in ['en', 'zh-CN', 'ar']:
        language = ui / 'I18n.qml'
        language.write_text(language.read_text().replace('Translations.languageFor(preferences.language, Qt.locale().name)', json.dumps(os.environ['PREVIEW_LANGUAGE'])))
    component = ui / 'Content.qml'
    component.write_text('''import QtQuick
import "."
MainView {
    objectName: "main"
    anchors.fill: parent
    backend: Backend {}
}''')
    return component


with tempfile.TemporaryDirectory() as temp:
    window = Path(temp) / 'Preview.qml'
    window.write_text('''import QtQuick
Window {
    visible: true
    width: 1200
    height: 760
    title: "Raytone Models · UI Preview"
    property var page
    function refresh(url: string): bool {
        const component = Qt.createComponent(url)
        if (component.status !== Component.Ready) {
            console.warn(component.errorString())
            return false
        }
        const state = page ? { current: page.current, preferredRailWidth: page.preferredRailWidth } : {}
        const next = component.createObject(contentItem, state)
        component.destroy()
        if (!next) return false
        if (page) page.destroy()
        page = next
        return true
    }
}''')
    engine = QQmlApplicationEngine(str(window))
    engine.rootContext().setContextProperty('previewChatToken', os.getenv('RAYTONE_CHAT_TOKEN', ''))
    engine.rootContext().setContextProperty('previewChatDirectory', os.getenv('RAYTONE_CHAT_DIR', str(Path.home() / '.local/state/raytone-chat-preview')))
    if not engine.rootObjects():
        raise SystemExit(1)
    view = engine.rootObjects()[0]
    if os.getenv('RAYTONE_DEMO'):
        view.setTitle('Raytone · Box H5 离线联调')
    def refresh():
        try:
            folder = Path(tempfile.mkdtemp(dir=temp)) / 'app'
            component = prepare(folder)
            if view.refresh(QUrl.fromLocalFile(str(component)).toString()):
                print('Preview updated', flush=True)
                return True
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            print(error, file=sys.stderr)
        return False

    if not refresh():
        raise SystemExit(1)
    if os.getenv('RAYTONE_DEMO'):
        view.property('page').setProperty('current', 4)
    if not os.getenv('CAPTURE') and not os.getenv('CHECK_UI'):
        watcher = QFileSystemWatcher()
        debounce = QTimer(singleShot=True, interval=220)

        def reload_ui():
            root = repo / 'app'
            tracked = set(watcher.files() + watcher.directories())
            paths = {str(root), *(str(path) for path in root.rglob('*'))}
            if paths - tracked:
                watcher.addPaths(list(paths - tracked))
            refresh()

        watcher.fileChanged.connect(lambda path: debounce.start())
        watcher.directoryChanged.connect(lambda path: debounce.start())
        debounce.timeout.connect(reload_ui)
        watcher.addPaths([str(repo / 'app'), *(str(path) for path in (repo / 'app').rglob('*'))])
    if os.getenv('CHECK_UI'):
        from check_ui import check
        try:
            check(view)
        finally:
            delete(engine)
        sys.exit()
    if os.getenv('CAPTURE'):
        if os.getenv('PREVIEW_MODE') in ['light', 'dark']:
            from PySide6.QtQml import QQmlExpression
            QQmlExpression(engine.contextForObject(view.property('page')), view.property('page'), 'Theme.mode = ' + json.dumps(os.environ['PREVIEW_MODE'])).evaluate()
        view.resize(int(os.getenv('VIEW_WIDTH', '1200')), int(os.getenv('VIEW_HEIGHT', '760')))
        main = view.findChild(QObject, 'main')
        def capture(index):
            view.grabWindow().scaledToWidth(view.width(), Qt.SmoothTransformation).save(f"{os.environ['CAPTURE']}-{index}.png")
            if index == 7:
                app.quit()
                return
            main.setProperty('current', index + 1)
            QTimer.singleShot(420, lambda: capture(index + 1))
        QTimer.singleShot(600, lambda: capture(0))
    view.frameSwapped.connect(lambda: print('Rendered', flush=True), Qt.SingleShotConnection)
    app.exec()
    delete(engine)
