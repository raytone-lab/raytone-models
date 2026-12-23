# Raytone 桌面 / Box H5 离线原型

本文描述旧的独立预览环境，不是盒子安装说明。当前真机方案见[原生同屏协议](docs/SYNC-PROTOCOL.md)与[部署说明](docs/DEPLOYMENT.md)。

当前是单机、单用户、单活动会话的离线接口原型，非真机 API。使用现有桌面 QML 和 Box `web/remote.html`，不部署、不访问真实模型。文本分片回显，视频为 FFmpeg 测试片。桌面未设置 `RAYTONE_CHAT_TOKEN` 时仍走原流程，不导入或覆盖本地对话。

## 交付范围与回归检查

桌面已接入 `release/v0.2.0` 的推理监控、独立窗口和睿动 AI 按需启动流程。默认使用本机 CLI 和签名配方。共享服务仍用于离线联调，真实执行器和 Box H5 需要单独验收。升级前备份数据和安装包，保留目标设备的本地签名配方、信任配置和引擎镜像。

在安装了 Quickshell 的机器上运行 `tests/ui/handoff-probe`，可以用模拟 CLI 检查模型冷启动、监控、工作台失败重试和草稿隔离。运行 `tests/ui/app-smoke` 检查真实后端加载。真机还需通过配方开关启动模型，在对话页生成结果，核对监控数据并停止本次测试实例。

**同步的是状态，不是桌面画面，也不是两份 UI 源码。** 真机 H5 在 `mobile/` 下。旧的离线测试仍需独立的 Box 预览工程（含 `dev/console.mjs`）。桌面改样式不会自动更新 H5。两端使用同一套场景 ID、命令、快照和产物 ID，不使用翻译后的标题做主键。

| 责任端 | 对接位置 | 职责 |
|---|---|---|
| 桌面 | `app/pages/ChatPage.qml`、`app/components/ChatLink.qml`、`ChatVideo.qml` | 提交命令，长轮询共享快照，渲染对话、输入和视频；共享模式断线时禁止另起本地任务 |
| H5 | Box 的 `web/remote.js`、`web/conversation.js` 等 | 打开 `/remote#history`，读取 `/api/state` 的 `chat`，订阅 `/ws/state`；重连拉全量。仅 `chatCommands === true` 时允许写入，不保存独立历史 |
| Box 网关 | 参考 `tests/ui/box_demo.py`，不要上线此脚本 | 配对鉴权，按用户和设备绑定工作区，将命令和媒体请求转给盒内服务；不能信任前端自报的工作区 |
| 盒内服务 | 参考 `core/chat_preview.py` 的 `Workspace` | 唯一的会话、上下文、生成任务与产物权威来源；推理只执行一次 |

例如手机输入时，H5 提交 `draft` → 网关转发 → 服务更新当前会话草稿并递增 `seq` → 桌面挂起的 GET 立即返回 → QML 更新输入框。只有 `send` 才生成。反向操作由网关通过 `/ws/state` 推给手机。应用远端状态时抑制本地事件回发，避免重复写入和播放循环。

## 真实盒子接入清单（待开发和验收）

1. **准备测试盒。** 先备份历史和产物。安装匹配版本的 Qt、Quickshell、多媒体后端、图像插件，检查 `packaging/PKGBUILD` 中的图片和 `*.frag.qsb` 都已打包。先不设置共享变量，验证原桌面可启动、真实模型可独立运行。不要把 `FixtureBackend.qml` 替换进正式包。
2. **接真实执行器。** 用真实模型清单和已验证的视频参数替代 `MODELS`、`OPTIONS`，不要只改模型名。在生产服务中注入 `generate(session, publish, output)`，禁止默认回退到 `mock_generate`。文本用 `context(session['messages'][:-1])` 构建上下文，`publish` 写累计全文；视频写指定临时 MP4，成功后再发布。停止必须取消对应引擎任务并清理临时文件，不能只关 HTTP 连接。配置超时、重启恢复、配额和删除策略。
3. **部署内部服务。** 使用受控服务账户和持久目录，保证每个工作区只有一个写入者。当前原型仅适合单用户；多用户要先实现隔离。服务就绪后再启动共享桌面，二者使用同一受限目录、同一内部令牌和约定的回环地址。密钥由服务管理器注入，不能写进仓库、日志、URL 或 H5。桌面需要读取已授权的 MP4；目录分离时需改用鉴权媒体接口。旧桌面历史不会自动迁移。
4. **发布网关与 H5。** 手机只访问配对盒子的 HTTPS 域名，不能填手机自己的 `127.0.0.1`。同源代理 WebSocket、命令和 `/media/{artifact_id}`，逐请求校验会话权限、Origin 和写入防伪，转发 Range/206。生产环境不得开放 4180、4181、18761。先发布兼容旧客户端的只读状态，再部署 H5，最后按配对设备打开 `chatCommands`。首次共享前告知用户未发送的输入也会出现在大屏上。
5. **回滚。** 关闭写入能力并停止接收新任务，等待或明确取消在途任务，备份数据库和产物，恢复上一版网关、H5 和桌面；移除共享环境变量后重启桌面恢复独立模式。不要将离线演示库覆盖到用户目录。

### 桌面五场景与全部配方

正式桌面从 `raytone-models recipes --json` 的 `scenes` 字段读取本机组合。点击卡片可检查模型名称、引擎和配方标注的内存需求，再确认启停。右上角的「全部配方」保留单个配方的下载和启停入口。旧版 CLI 不提供场景时直接显示配方列表。

| 场景 | 本机签名配方 ID |
|---|---|
| 全能 | qwen35-4b、z-image-turbo、funasr-zh-stack、qwen3-tts |
| 日常主力 | qwen4-35b-a3b |
| 编程 | qwen38-27b-coder |
| 多媒体创作 | z-image-turbo、ace-step1-5、pi-h3 |
| 知识库 | qwen38-27b-nvfp4、embeddinggemma-2，仅对话和嵌入，未接入 OCR、重排和文档索引 |

场景映射见 `core/scenes.py`。启动前按当前设备重新验证签名、模型、参数和内存。已有实例时先手动停止，避免打断现有任务。场景逐个启动，进度按通过健康检查的实例数计算。启动失败时尝试回收本次创建且注册信息仍匹配的实例。若进程中断，可在「运行中」核对实际状态。

`tests/ui/FixtureBackend.qml` 仅提供演示，预览的模型、预算和模拟进度不用于真机。真机切换场景使用 `/api/desktop` 的 `scene` 指令，不要用聊天接口的 `mode` 或 `stop` 控制模型。

### 桌面离线预览目标清单（非真机签名配置）

桌面离线预览以 2026-12-22 的五场景清单为准，替代旧 V3 数值。以下是配方级规划值，不是实时可用内存或单模型测量值。含引擎磁盘和去重总量按交付表取值，不直接累加。真机仍需校验实际模型版本、签名、磁盘、内存、独占约束和引擎可用性，不能直接执行预览数组。

| ID / 场景 | 模型（按展示顺序） | 数量 | 内存 G | 磁盘含引擎 G |
|---|---|---:|---:|---:|
| all 全能 | Qwen3.8-27B、Z-Image-Turbo、SenseVoice-Small、Kokoro-82M、PP-OCRv6、EmbeddingGemma-2、BGE-Reranker-v2-M3、ACE-Step 1.5 | 8 | 99.00 | 115.31 |
| daily 日常主力 | Qwen4-35B-A3B · PLE-SSD | 1 | 88.90 | 99.30 |
| code 编程 | NemoChonk-Nano-95B-A7B | 1 | 88.70 | 137.40 |
| media 多媒体创作 | Z-Image-Turbo、MiniMax-H3 | 2 | 89.00 | 87.50 |
| kb 知识库 | Muse-Glimmer 1.5-30B、EmbeddingGemma-2、BGE-Reranker-v2-M3、PP-OCRv6 | 4 | 60.70 | 83.23 |
| 去重合计 | 五套配方共享同一模型标识 | 12 | 389.80 | 472.21 |

### H5 场景同步建议（尚未上线）

- 两端只提交目标场景 ID、请求 ID 和期望版本。盒端对整机加互斥锁，检查在途生成，冲突时拒绝并提示，不静默中断。返回任务 ID，广播实际活动场景、目标场景、阶段、已用时间、可空进度、错误及状态版本。重连按快照恢复，不重新启动。
- 适配桌面 `requestProfile`、`pendingProfile`、`profileProgress`、`elapsedSeconds`、`activeProfile` 和 H5 对应状态。进度为 0–1；无可靠进度时先实现不确定态，只显示阶段和计时，不能用固定时长假装成功。全部模型通过健康检查才显示 100% 和详情。失败时报告实际在运行的实例，尝试恢复原场景，恢复失败则明确提示。完成后再用正式能力标记启用新页面，不能直接打开预览开关。

### 上线前双端验收

- 同一配对工作区内，手机与桌面各发一轮，检查 `session_id` 一致、上下文连续、每次发送只有一个 `task_id`；重试不重复推理。未配对或其他用户无法读写消息和视频。
- 双向测试打字、清空、切模式、新建、历史恢复、停止、视频参数与内联播放/暂停/拖动；检查两端 `artifact_id` 相同。若浏览器阻止自动播放，应提供手动播放入口。
- 测试断网重连、版本冲突、服务重启、磁盘满和取消失败；切页不丢任务、不自动重发。五个配方逐项验证互斥、进度、失败恢复和资源读数，确认两端与引擎实际状态一致。

## 演示

在仓库根目录运行。需要 Python 3.11+、PySide6（含同版本 PySide6-Addons 的 Qt Multimedia，Qt 6.9+）、`aiohttp>=3.12,<4`、Node 22、已安装依赖的 Box 项目及提供 libx264 的 ffmpeg。预览工具随仓库放在 `tests/ui/`，可用 `RAYTONE_DESKTOP_PREVIEW` 指定脚本绝对路径。只看桌面模拟界面可运行 `PREVIEW_LANGUAGE=zh-CN python tests/ui/preview.py`。

```sh
export RAYTONE_H5_DIR='/absolute/path/to/Box'
python tests/ui/launch_demo.py
```

替换为独立 Box 仓库根目录，需包含 `dev/console.mjs` 和 `web/`。启动器要求 4180、4181、18761 空闲，启动 Box `dev/console.mjs --offline-preview`、共享服务、演示网关和独立桌面窗口。关闭该窗口结束演示并删除临时库和视频。不要使用真实数据：4181 只限制本机访问，不做用户鉴权。本机浏览器打开：

- [轻量问答](http://127.0.0.1:4181/remote#play/chat)：桌面和 H5 轮流提问，生成时可在桌面停止。
- [统一对话（推荐入口）](http://127.0.0.1:4181/remote#history)：Box 项目 `web/remote.html`、`web/remote.js`、`web/conversation.js`、`web/conversation.css` 需一起更新。`chatCommands:true` 开启输入、文本与视频切换、参数、历史和停止；通过同源 POST `/api/chat/commands` 传递完整命令。未提供能力标记时保持只读。移动端可直接切换视频，无需桌面预先切换。
- [视频](http://127.0.0.1:4181/remote#play/video)：先在桌面切到视频，再在 H5 输入提示词。H5 场景不自动跳转。

## 共享服务契约

单独启动：设置随机 `RAYTONE_CHAT_TOKEN`（至少 32 个 ASCII 字符，建议 `secrets.token_hex(32)`）及独立绝对路径 `RAYTONE_CHAT_DIR`，运行 `python -m core.chat_preview`。同机桌面进程继承这两个变量。每个目录只启动一个实例。SQLite 和 MP4 留在该目录，桌面直接读文件。服务只监听 `127.0.0.1:18761`，HTTP 请求带 `Authorization: Bearer <token>`，不能从手机直接访问。下列接口供网关在盒子内部调用。

- `GET /api/chat/state` 返回快照。可带 `?after=<epoch>:<seq>`，有变化立即返回，否则最多等 15 秒。桌面使用长轮询。
- `WS /ws/chat` 连接后 5 秒内发首帧 `{"token":"..."}`，失败关闭码 1008。之后只接收完整快照，首次连接及重连均下发当前值。不要通过 WS 写命令。
- `POST /api/chat/commands` 发送 JSON，成功返回 `{receipt:{request_id,session_id,version,task_id?},state}`；send/stop 返回任务 ID。
- `GET /api/chat/artifacts/{artifact_id}` 获取 MP4，支持 Range。由同源网关代理媒体鉴权，禁止把密钥放进 URL。

快照示意（ID 简写）：

```json
{
  "epoch":"boot1","seq":2,"version":1,"busy":true,
  "current":{"id":"s1","mode":"text","model":"inkling2-mini","options":{},"messages":[
    {"id":"u1","role":"user","task_id":"t1","content":"你好","status":"completed"},
    {"id":"a1","role":"assistant","task_id":"t1","content":"联调","status":"running","model":"inkling2-mini","options":{}}
  ]},
  "sessions":[{"id":"s1","mode":"text","title":"你好","modified":1800000000000}],
  "models":{"text":["inkling2-mini","DeepSeek-R1-Distill-7B"],"video":["pi-h3"]},
  "options":{"size":["480p","768p"],"seconds":[5,10],"steps":[2,4]}
}
```

同一 epoch 仅接受更大 seq，按消息 id 替换全文而不是拼接分片。进程重启 epoch 改变，重新拉取快照。version 在持久化命令成功或任务结束时增加，流式分片不改变 version。sessions 只列非空会话，modified 为毫秒。服务端组装已完成的对话对和当前问题；取消、失败、中断的轮次不进入后续上下文。

### 大屏联动

桌面保持在「对话」，H5 使用 `#history`。两端仍使用 QML 和 Web 各自的播放器，不传输屏幕画面。下列临时命令也走 `/api/chat/commands`，除 request_id、version、session_id 外必须带当前 epoch、每个客户端实例唯一的 writer 和递增正整数 order。每个 writer 的同类旧事件会被忽略，跨端以服务端接收顺序为准。仅增加 seq，不改变 version，不写入 SQLite，不发起生成。

- `draft`：content 为完整未发送文本（可为空，最多 12000 字符），约 65 ms 合并一次。服务端快照 `draft` 按会话隔离，发送、删除或服务重启清空。桌面暂存尚未确认的输入，重连时仅向对应会话同步草稿。注意：输入内容在发送前就对同一工作区的配对屏幕可见。
- `playback`：artifact_id 必须属于当前会话，playing 为布尔值，position_ms 为毫秒整数。快照 `playback` 另含 writer、request_id 和服务端 at_ms。只应用未处理的远端事件，播放时补偿传输时间。切换会话清空播放状态。演示环境同机时钟；真机须校准时钟差、处理浏览器自动播放限制并验证网络延迟。音量和全屏为本地设置。

自动联调：使用含一条 5 秒视频的活动会话备份作为 `RAYTONE_DEMO_RESTORE`，设置 `RAYTONE_DESKTOP_PREVIEW` 为 `tests/ui/check_live_controls.py` 的绝对路径后运行 `launch_demo.py`。需要 Node Playwright 和 Chromium。

```json
{"op":"send","request_id":"mobile-unique-uuid","version":0,"session_id":"s1","content":"你好"}
```

每条命令带 `op`、唯一 `request_id` 和最新 `version`。超时重试必须原样复用请求，返回原回执和最新状态。不同载荷复用 ID 返回 409 `request_id_reused`。

| op | 其他字段 | 行为 |
|---|---|---|
| new / mode | mode: text 或 video | 新建 / 恢复此模式上次会话，影响双端 |
| select / delete | session_id | 选择 / 删除历史，删除当前会话后创建空会话；视频文件未联动回收 |
| configure | 当前 session_id，model 或 options | 从快照能力列表选取；视频选项需完整提交 size、seconds、steps |
| send | 当前 session_id，content | 1–12000 字符；一次只创建一个任务 |
| edit | 当前 session_id，message_id，content | 仅已完成的文本消息；标记 edited，不重算历史 |
| stop | 当前 session_id，task_id | 只取消当前生成，不卸载模型、不清队列 |

任务状态 `running → completed / cancelled / failed / interrupted`。视频成功在回复上返回 `artifact_id`。关闭页面不取消任务，服务重启未完成任务标记 interrupted。生成中其他命令返回 409 busy。遇到 409 stale_version / not_active / not_running 先重新同步，再请用户确认，不向新会话自动重发。业务错误为 `{error: code}`；还应处理参数错误 400、鉴权 401/403、资源不存在 404 和格式错误 415。

## Box 接入边界

`tests/ui/box_demo.py` 仅用于演示。`/api/state` 和 `/ws/state` 将完整快照放在 `chat`，并投影 `scene/prompt/text/media/busy/phase` 给原场景页；`/api/result/{chat|video}` 返回对应活动结果。`/api/action` 的 `action:scene` 映射为 send，chat 对应 text。旧页面没有传会话版本和幂等键，演示网关临时取当前值，不能用于生产防重。`/api/history` 仍是配方记录。原 H5 的模型标签和其他设备状态来自离线样例，不代表共享服务的真实能力。未把队列 cancel 或模型 stop 映射为生成停止。

正式接入需在现有 Box 网关完成配对、用户授权与会话隔离，使用 HTTPS/WSS，同源转发并保留客户端 request_id、session_id、version、task_id。禁止暴露本机服务或把内部令牌发给浏览器。盒端需将 mock_generate 替换为复用既有 `raytone-models chat` / `video` 的单一执行器，验证流式输出、取消子进程、产物权限与回收；不要让两端各发一次推理。仍需真机验收。

自动验证：安装 Node Playwright 和 Chromium，确保 Node 能解析 playwright，关闭演示释放端口后执行 `python tests/ui/check_shared_chat.py`。该测试使用浏览器路由桥接，独立于 4181 演示网关。
