# 真机同屏协议

H5 通过 `mobile/dev/connect.mjs` 访问盒子。`box_worker.py` 调用 Quickshell 的 `mobile.dispatch`；`app/shell.qml` 只注册一次，`MainView.mobileRequest()` 分发。桌面负责会话、推理和归档。不要同时启用 `core.chat_preview`。

## 状态与控制

- 首次进入及重连读取 `GET /api/state`，订阅 `/ws/state`。检查 `desktopLinked`、`chatCommands` 和 `chat.current`，以桌面快照为准。连接同一桌面时只接受更新的 `seq`；`epoch` 变化后丢弃旧请求。
- `POST /api/desktop`：`page`、`layout`、`scene`。快速启动内部键仍为 `recipes`。场景传 `id`、真实 `parts` 和布尔 `stop`，不按翻译后的名称匹配。`sceneLoad` 返回 `id`、`elapsed`（秒）、`progress`（0–1）及同义字段 `stop`、`stopping`。启动命令结束不等于模型就绪，以实际实例状态为准。
- `POST /api/chat/commands`：`new`、`mode`、`select`、`configure`、`draft`、`send`、`stop`、`playback`。请求带 `epoch`、`session_id`、`version`、`request_id`；`select` 指向目标会话。发生版本冲突时刷新状态，不自动重复生成。`stop` 仅停止生成。

## 输入与视频

- `draft` 和 `playback` 另带 `writer` 和递增的 `order`。桌面按来源和操作分别过滤重复及乱序事件。
- `draft` 包含 `content`，可附 `selectionStart`、`selectionEnd`（UTF-16 偏移）和 `selectionDirection`。仅移动选区也会同步。旧 H5 不传选区时按文本差异推断位置。组词期间不提交半成品，桌面也不允许远程覆盖正在组词的输入。
- `playback` 携带 `artifact_id`、`playing`、`position_ms`。网关和桌面只匹配当前会话在 `~/Videos/Raytone` 下的 MP4，以规范路径的 SHA-256 作为 ID，不接受客户端路径。`chat.playback` 返回事件及 `at_ms`；自身事件不回放，切换视频时暂停其他播放器。浏览器禁止自动播放时需用户点按。
- 原生快照缺少 `playback` 字段表示旧桌面不支持播放控制。`null` 表示支持但尚无事件。
