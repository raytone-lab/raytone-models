import QtQuick
import QtQuick.LocalStorage
import ".."

QtObject {
    id: archive
    required property bool preview
    property var database: null
    property var entries: []
    property bool failed: false

    function transact(operation) {
        try {
            if (!database) {
                const connection = LocalStorage.openDatabaseSync(preview ? "raytone-preview-chats" : "raytone-chats", "1.0", "Raytone", 0)
                connection.transaction(transaction => {
                    transaction.executeSql("CREATE TABLE IF NOT EXISTS chats (id TEXT PRIMARY KEY, video INTEGER, title TEXT, modified INTEGER, data TEXT, draft INTEGER DEFAULT 0)")
                    const columns = transaction.executeSql("PRAGMA table_info(chats)").rows
                    for (let index = 0; index < columns.length; index++) {
                        if (columns.item(index).name === "draft") return
                    }
                    transaction.executeSql("ALTER TABLE chats ADD COLUMN draft INTEGER DEFAULT 0")
                    transaction.executeSql("UPDATE chats SET draft = 1 WHERE CASE WHEN json_valid(data) THEN length(trim(json_extract(data, '$.draft'))) > 0 ELSE 0 END")
                })
                database = connection
            }
            database.transaction(operation)
            failed = false
            return true
        } catch (error) {
            failed = true
            console.warn("Chat archive unavailable", error.message)
            return false
        }
    }

    function write(key, video, title, data) {
        return transact(transaction => transaction.executeSql(
            "INSERT OR REPLACE INTO chats (id, video, title, modified, data, draft) VALUES (?, ?, ?, ?, ?, ?)", [key, video ? 1 : 0, title, Date.now(), JSON.stringify(data), data.draft.trim() ? 1 : 0]))
    }

    function read(key) {
        let data = null
        transact(transaction => {
            const rows = transaction.executeSql("SELECT data FROM chats WHERE id = ?", [key]).rows
            if (rows.length) data = JSON.parse(rows.item(0).data)
        })
        return data
    }

    function remove(key) {
        return transact(transaction => transaction.executeSql("DELETE FROM chats WHERE id = ?", [key]))
    }

    function refresh() {
        const records = []
        const success = transact(transaction => {
            const rows = transaction.executeSql("SELECT id, video, title, modified, draft FROM chats ORDER BY modified DESC").rows
            for (let index = 0; index < rows.length; index++) records.push(rows.item(index))
        })
        if (success) entries = records
        return success
    }
}
