import QtQuick
import QtQuick.Controls
import Quickshell
import "app" as App
import "app/components" as Components

ShellRoot {
    id: root
    App.Backend { id: be; cli: Quickshell.env("RAYTONE_UI_FAKE_CLI"); automaticUpdates: false }
    Components.ChatLink { id: link; token: ""; offline: true }
    FloatingWindow {
        visible: true
        implicitWidth: 1200
        implicitHeight: 760
        App.MainView { id: ui; anchors.fill: parent; backend: be; current: 1 }
    }
    function find(item, key) {
        if (item.objectName === key) return item
        for (const child of item.children) {
            const match = find(child, key)
            if (match) return match
        }
        return null
    }
    function fail(why) {
        console.error("HANDOFF FAIL", test.stage, why)
        Qt.quit()
    }
    Timer {
        id: test
        interval: 50
        repeat: true
        running: true
        property int stage: 0
        onTriggered: {
            const run = root.find(ui, "model:snap")
            const monitor = root.find(ui, "inferenceMonitor")
            const workspace = root.find(ui, "openWorkspace")
            if (stage < 5 && be.lastError) return root.fail(be.lastError)
            switch (stage) {
            case 0:
                if (!run?.enabled || !be.recipes.length) return
                run.click()
                stage++
                break
            case 1:
                if (be.busy) return
                if (!be.instances.length || be.instances[0].ready || run.enabled)
                    return root.fail("cold start was not guarded")
                if (!root.find(ui, "recipe:single")?.checked) return root.fail("recipe did not register")
                stage++
                break
            case 2:
                if (!be.instances[0]?.ready) return
                if (!run.enabled || !run.checked) return root.fail("ready model cannot stop")
                ui.current = 3
                root.find(ui, "runningTabs").selected(1)
                stage++
                break
            case 3:
                if (!monitor.visible || !monitor.gpu.busy) return
                if (monitor.key !== "test" || monitor.point.ttft !== 250 || monitor.gpu.watts !== 11.5
                        || monitor.counters.kv_fraction !== 0.25) return root.fail("monitor fields")
                ui.current = 5
                stage++
                break
            case 4:
                if (!workspace?.enabled) return
                if (be.monitoring) return root.fail("polling after leaving Running")
                workspace.click()
                stage++
                break
            case 5:
                if (!be.workspaceStarting) return
                if (workspace.enabled) return root.fail("duplicate workspace launch")
                stage++
                break
            case 6:
                if (be.workspaceStarting) return
                if (!workspace.enabled || !be.workspaceFailed) return root.fail("no retry")
                ui.current = 4
                const chat = root.find(ui, "chatPage")
                const input = root.find(ui, "chatInput")
                input.text = "local draft"
                if (!chat.persist()) return root.fail("cannot save draft")
                const key = chat.activeKey
                if (!chat.navigate(true, "") || input.text || !chat.navigate(false, key) || input.text !== "local draft")
                    return root.fail("local draft lost across mode switch")
                input.clear()
                if (!chat.persist() || chat.activeKey) return root.fail("cannot remove empty draft")
                link.receive({epoch:"first", seq:1, current:{id:"a"}})
                link.editDraft("unsent")
                stage++
                break
            case 7:
                // Let the debounce timer expire with no network and change sessions.
                stage++
                break
            case 8:
                link.receive({epoch:"new", seq:1, current:{id:"b"}})
                if (link.draftFor("b","other") !== "other" || link.draftFor("a","old") !== "unsent")
                    return root.fail("offline draft isolation")
                be.agents = [{id:"codesphere", name:"Raytone AI", supported:true, web_only:true, workspace_state:"active"}]
                ui.current = 5
                stage++
                break
            case 9: {
                const toggle = root.find(ui, "agentSwitch-codesphere")
                if (!toggle?.checked || !toggle.visible || workspace.visible) return root.fail("managed workspace switch")
                toggle.click()
                stage++
                break
            }
            case 10: {
                const cancel = root.find(ui.Overlay.overlay, "cancelWorkspaceStop")
                if (!cancel?.visible || be.workspaceStopping) return root.fail("confirmation required")
                cancel.click()
                stage++
                break
            }
            case 11:
                if (be.workspaceStopping || !root.find(ui,"agentSwitch-codesphere").checked)
                    return root.fail("cancel changed workspace state")
                console.log("HANDOFF PASS")
                Qt.quit()
                break
            }
        }
    }
}
