const labels = {
  快速启动:'Quick start', 模型:'Models', 对话:'Chat', 设备:'Device', 主导航:'Main navigation',
  切换深浅主题:'Toggle light or dark mode', 扫一扫连接设备:'Scan to connect', 扫一扫:'Scan',
  连接中:'Connecting', 正在重连:'Reconnecting', 连接中断:'Disconnected', 设备在线:'Online',
  桌面已连接:'Synced', '设备在线 · 未同屏':'Not synced', 离线预览:'Preview', 已连接:'Connected',
  取消:'Cancel', 确认:'Confirm', 返回:'Back', 刷新:'Refresh', 完成:'Done', 重试:'Retry', 重新检测:'Check again',
  复制:'Copy', 已复制:'Copied', 编辑:'Edit', 保存:'Save', 删除:'Delete', 移除:'Remove', 选择:'Select', 请选择:'Select',
  重新启动应用:'Restart app', 取消排队:'Leave queue', '正在连接盒子…':'Connecting to Box…',
  '正在启动 Raytone…':'Starting Raytone…', '未能打开 Raytone':'Could not open Raytone',
  '正在同步设备信息…':'Syncing device…', '正在同步盒子信息…':'Syncing Box…',
  '已连接盒子，正在打开 Raytone…':'Connected. Opening Raytone…', 桌面应用未连接:'Desktop app offline',
  '暂时连不上盒子。请确认手机和盒子在同一局域网。如果盒子刚开机，请稍后重试。':'Make sure your phone and Box are on the same network. If Box just started, try again shortly.',
  '暂时无法连接设备。':'Device unavailable. Try again shortly.', '请扫描设备二维码':'Scan the device QR code',
  '正在读取…':'Loading…', '正在提交…':'Submitting…', '正在切换…':'Switching…', '正在生成…':'Generating…',
  '等待设备超时，请刷新确认模型状态。':'Device timed out. Refresh to check model status.',
  通用模式:'All-round', 全能:'All-round', 日常工作:'Daily driver', 日常主力:'Daily driver', 编程助手:'Coding', 编程:'Coding',
  图像与视频:'Multimedia creation', 多媒体创作:'Multimedia creation', 知识库:'Knowledge base',
  模型状态:'Model status', 读取设备状态:'Checking status', 可用内存:'Free memory', 可用内存占比:'Free memory percentage',
  等待桌面连接:'Waiting for desktop', 设备空闲:'Idle', 组合模型:'Models', 规划占用:'Est. memory', 未启用场景:'No active profile',
  启动中:'Starting', 已启动:'Running', 未启动:'Stopped', 关闭中:'Stopping', 使用中:'In use', 排队中:'Queued', 未就绪:'Not ready', 按需加载:'On demand',
  盒子暂未提供此场景的模型信息:'No model details available for this profile.',
  盒子缺少该场景所需的模型:'Required models are missing.', 盒子未提供该场景的开关:'This profile cannot be toggled on this Box.',
  盒子上的组合模型尚未就绪:'The models in this profile are not ready yet.', '原场景仍在运行，请稍后重试':'The previous profile is still running. Try again shortly.',
  '场景已更新，请重新选择':'Profiles changed. Select again.', '尚未确认切换完成，请核对设备状态':'Switch not confirmed. Check device status.',
  '尚未确认场景启动，请检查盒子状态':'Start not confirmed. Check your Box.', '当前场景不可用，请选择其他场景或联系机主。':'Choose another profile or contact the owner.',
  场景组合:'Profiles', '按主要用途选择。常用模型提前启动，其他模型用到时再加载。':'Choose a profile. Frequently used models start first; others load on demand.',
  扩展场景:'More profiles', '查看待安装模型和 SSD 空间':'Models to install and SSD space', 全部组合:'All profiles', 返回快速启动:'Quick start', 返回场景:'Profiles',
  应用组合:'Apply profile', 开始使用:'Get started', 模型怎么搭配:'Model combinations', '以下模型尚未启用。这里只提供下载方案，不会自动下载或安装。':'These models are not enabled. Nothing will download or install automatically.',
  轻量问答:'Quick chat', 通用问答:'General chat', 深度分析:'Deep analysis', 代码助手:'Coding assistant', 语义检索:'Semantic search', 中文朗读:'Chinese speech',
  图像创作:'Image creation', 音乐创作:'Music creation', 视频生成:'Video generation', 'Raytone 文本与视频':'Raytone text and video',
  生图:'Image', 语音识别:'Speech recognition', 语音合成:'Text to speech', 嵌入:'Embeddings', 重排:'Reranking', 音乐:'Music',
  本地模型:'Local models', 切换到列表视图:'List view', 切换到卡片视图:'Card view', 刷新模型列表:'Refresh models', 搜索模型或场景:'Search models or profiles',
  筛选模型:'Filter models', 全部:'All', 运行中:'Running', 可启动:'Ready', 没有匹配的模型:'No matching models', '正在读取模型清单…':'Loading models…',
  '模型清单暂时无法读取。请点刷新重试。':'Could not load models. Tap refresh to retry.', '当前没有发现本地模型。':'No local models found.',
  下载中:'Downloading', 已安装:'Installed', 部分文件就绪:'Partial', 待补齐:'Incomplete', 已停止:'Stopped', 正在启动:'Starting', 未关联场景:'No profile', 状态未知:'Unknown',
  格式:'Format', 磁盘:'Disk', 内存:'Memory', 上下文:'Context', 文件:'Files', 运行:'Run', 验证模型:'Test model', 查看条件:'Requirements', 停止模型:'Stop model', 启动模型:'Start model',
  快速压测:'Benchmark', 收起详情:'Show less', 用途:'Use', 标准场景:'Profile', 版本:'Version', 引擎:'Engine', 端口:'Port', 文件数:'File count', 首字延迟:'First token',
  模型格式:'Model format', 量化精度:'Quantization', 磁盘占用:'Disk usage', 上下文长度:'Context length', 来源:'Source', 组件:'Components', 场景模型:'Profile models', 其他模型:'Other models', 系统服务:'System services',
  开机常驻文本模型:'Default text model', 应用设置:'Apply settings', 重新启动:'Restart', 模型加速:'Acceleration', 全部恢复原方案:'Reset all',
  '每项设置会影响所有使用该模型的人。未启动的模型会在下次加载时应用设置。':'Settings affect everyone using the model. Stopped models apply changes on their next start.',
  新任务:'New task', 模型详情:'Model details', 切换功能:'Switch task', 回答模式:'Response mode', 快速回答:'Quick answer', 深度思考:'Reasoning', 代码编辑:'Edit code', 原始代码:'Original code',
  输入内容:'Input', 添加图片:'Add image', 移除图片:'Remove image', 待识别的图片:'Image to process', 发送:'Send', 最近结果:'Latest result', 修改前:'Before', 修改后:'After', 修改后的完整代码:'Updated code', 复制代码:'Copy code',
  '✓ 模型已跑通':'✓ Model verified', '✓ 模型已跑通（模拟）':'✓ Model verified (preview)', 模型已启动:'Model started', 状态:'Status', 内存预算:'Memory budget', 待验证:'Unverified', 输出:'Output', 加载方式:'Load mode',
  历史对话:'History', '＋ 新对话':'+ New chat', '＋ 新视频对话':'+ New video', '＋ 新文本对话':'+ New chat', 对话模式:'Chat mode', 文本:'Text', 视频:'Video', 消息:'Message',
  '输入问题，或描述你想完成的任务…':'Ask a question or describe a task…', '描述场景、镜头和运镜，再写下对白、音效和音乐。':'Describe the scene, camera movement, dialogue and sound…',
  '想生成什么样的视频？':'What video would you like to create?', '今天想聊些什么？':'What’s on your mind?', 选择模型:'Choose model', 分辨率:'Resolution', 时长:'Duration',
  启动:'Start', 停止:'Stop', 停止生成:'Stop generating', 生成:'Generate', '放弃未发送的草稿？':'Discard your draft?', 继续编辑:'Keep editing', 放弃草稿并继续:'Discard and continue',
  '删除这段对话？':'Delete this chat?', 确认删除:'Delete chat', 暂无历史对话:'No chats yet', 编辑消息:'Edit message', '复制失败，请长按消息复制':'Press and hold the message to copy.',
  正在同步对话:'Syncing chat', '正在从盒子获取当前会话和消息。':'Loading your conversation from Box.', '同步中…':'Syncing…', 设备连接已过期:'Session expired', '请重新扫描盒子上的设备码。':'Scan the Box QR code again.',
  '请检查手机和盒子的网络连接。':'Check your phone and Box network connections.', 对话同步暂不可用:'Chat sync unavailable', '当前盒子尚未提供对话同步服务。':'This Box does not support chat sync yet.',
  暂无对话:'No chats yet', '在盒子上发起对话后，消息会显示在这里。':'Start a chat on Box to see your messages here.', 重新同步:'Sync again',
  '实时同步中断，请检查连接':'Sync interrupted. Check your connection.', '浏览器限制自动播放，请轻触视频继续':'Tap the video to start playback.', '草稿未同步，请重试':'Draft not synced. Try again.',
  '会话已发生变化，请核对后再操作':'The chat changed. Review it before continuing.', '操作未完成，请检查输入和连接':'Check your input and connection, then try again.',
  我的设备:'My device', '设置盒子 Wi-Fi':'Box Wi-Fi', 查看网络状态:'Network status', 盒子蓝牙:'Bluetooth', 连接键盘和鼠标:'Connect a keyboard or mouse', 连接其他盒子:'Connect another Box',
  扫描同一局域网内的设备码:'Scan a device on this network', 连接指南:'Connection guide', 连接其他设备:'Connect other devices', 成员与权限:'Members and permissions',
  '让电脑或手机与 Spark 连接同一局域网，再打开下方地址。':'Join the same network as Spark, then open the address below.', 显示登录二维码:'Show sign-in QR code',
  '本地模型 API':'Local model API', '在局域网应用里填写服务地址、个人密钥和已启动的模型名称。':'Enter the endpoint, personal key and running model name in your local app.',
  查看连接信息:'Connection details', 测试连接:'Test connection', 更换密钥:'Rotate key', '成员可使用授权的场景，查看自己的任务和个人密钥。':'Members can access assigned profiles, their own tasks and personal keys.',
  生成一次性邀请:'Create one-time invite', 团队成员:'Team members', 机主的登录设备:'Owner sessions', 维护与更新:'Maintenance and updates', 导出性能数据:'Export performance data', 服务版本:'Service version', 检查更新:'Check for updates',
  恢复常驻服务:'Restore default service', 从手机导入升级包:'Import update from phone', '选择 Raytone 签发的 .rtpkg 文件，最大 32 MiB。导入后可选择安装时间。':'Choose a Raytone-signed .rtpkg file (up to 32 MiB). You can install it later.',
  导入并验证签名:'Import and verify', 可安装版本:'Available versions', 安装所选版本:'Install selected version', 回退版本:'Roll back', 修复预装模型:'Repair bundled models', 检查并下载模型文件:'Verify and download files',
  设备证书:'Device certificate', 申请或导入证书:'Request or import certificate', 设备域名:'Device domain', '例如 7c2a.direct.raytone.ai':'e.g. 7c2a.direct.raytone.ai', 生成签名请求:'Create signing request',
  '证书链（PEM）':'Certificate chain (PEM)', 选择文件或粘贴已签发的证书链:'Choose a file or paste the signed chain', 导入证书:'Import certificate', 桌面遥控:'Remote desktop', 全屏:'Full screen', 'Spark 实时桌面':'Live Spark desktop',
  重连:'Reconnect', 退格:'Backspace', 回车:'Enter', 输入到当前窗口:'Type in the current window', 发送文字:'Send text',
  正在读取蓝牙状态:'Checking Bluetooth', 搜索附近设备:'Find devices', 已关闭:'Off', '正在搜索…':'Searching…', 开启蓝牙:'Turn on Bluetooth', 重新搜索:'Search again', 蓝牙服务未连接:'Bluetooth unavailable', 操作未完成:'Action incomplete',
  输入配对码:'Enter pairing code', 正在连接:'Connecting', 正在断开:'Disconnecting', 正在开启蓝牙:'Turning on Bluetooth', 蓝牙已关闭:'Bluetooth is off', 正在查找键盘和鼠标:'Searching for keyboards and mice', 未发现新设备:'No new devices found',
  '在蓝牙键盘上输入下方数字，然后按回车键。':'Type these digits on the Bluetooth keyboard and press Enter.', '开启后，盒子就可以搜索附近的键盘和鼠标。':'Turn on Bluetooth to find nearby keyboards and mice.',
  '请保持配对灯快闪，找到设备即可配对。':'Keep the pairing light blinking rapidly until your device appears.', '选择下方设备，与盒子配对。':'Select a device below to pair with Box.',
  '切到蓝牙模式，长按配对键至指示灯快闪。':'Switch to Bluetooth mode and hold the pairing button until the light blinks rapidly.', '请先让新设备进入配对模式。':'Put the new device in pairing mode first.',
  '长按键鼠的蓝牙配对键，直到指示灯快闪。':'Hold the pairing button until the light blinks rapidly.', 附近的设备:'Nearby devices', 信号已消失:'Out of range', 已配对:'Paired', 键盘:'Keyboard', 鼠标:'Mouse', 断开:'Disconnect', 连接:'Connect', 配对:'Pair',
  连接盒子:'Connect to Box', 连接设备:'Connect device', 连接方式:'Connection method', 首次热点:'Hotspot', 同网直连:'Same Wi-Fi', 异网引导:'Other Wi-Fi', 重新连接:'Reconnect', 查看连接步骤:'How to connect',
  连接设备热点:'Join the Box hotspot', '打开手机的 Wi-Fi 设置，加入机身标签上的热点。即使提示无法上网，也请保持连接。':'Open Wi-Fi settings and join the hotspot on the Box label. Stay connected even if your phone reports no internet.',
  连接同一网络:'Join the same network', '将手机连接到盒子所在的 Wi-Fi。如果盒子使用网线，请连接同一路由器。':'Connect your phone to the same Wi-Fi as Box. If Box uses Ethernet, use the same router.',
  暂时无法连接:'Unable to connect', '请确认盒子已开机。手机和盒子不在同一网络时，可切换 Wi-Fi 或连接设备热点。':'Make sure Box is on. Join the same Wi-Fi or connect to the Box hotspot.',
  正在连接设备:'Connecting to Box', '正在检查连接并同步模型与场景。':'Checking the connection and syncing models and profiles.', 已连接设备热点:'Hotspot connected',
  '可以直接使用本地模型，或为盒子设置 Wi-Fi。':'Use local models now or set up Wi-Fi for Box.', 找不到设备热点:'Hotspot not found', '靠近已开机的盒子，刷新手机的 Wi-Fi 列表。若盒子已联网，可改用同网连接。':'Move closer and refresh the Wi-Fi list. If Box is already online, join its network.',
  仍然无法连接:'Still unable to connect', '请检查网络。如果设备地址已变化，请重新打开设备入口。':'Check the network. If the address changed, scan the device QR code again.',
  热点名称:'Hotspot name', 见机身标签:'See device label', 热点密码:'Hotspot password', '已连接，继续':'Connected, continue', 找不到热点:'Can’t find the hotspot?', 设备热点:'Box hotspot', 使用热点继续:'Continue via hotspot', 返回热点设置:'Back to hotspot', 使用同一网络:'Use the same network',
  '同一 Wi-Fi 或设备热点':'Same Wi-Fi or Box hotspot', 局域网直连:'Local network', '已切换网络，重新连接':'Reconnect', 查看同网连接:'Use the same network',
  '盒子 Wi-Fi':'Box Wi-Fi', 重新扫描:'Rescan', 选择无线网络:'Choose Wi-Fi', '选择盒子要连接的 Wi-Fi，稍后请让手机加入同一网络。':'Choose Wi-Fi for Box, then join that network on your phone.',
  '当前 Wi-Fi':'Current Wi-Fi', '使用当前 Wi-Fi 继续':'Keep current Wi-Fi', 设备直连热点:'Box hotspot', 显示热点二维码:'Show hotspot QR code', 固定设备入口:'Device address', 添加网络:'Add network', 'Wi-Fi 名称':'Network name', 认证方式:'Security',
  'WPA / WPA2 个人':'WPA / WPA2 Personal', 'WPA3 个人':'WPA3 Personal', 开放网络:'Open network', 'Wi-Fi 密码':'Wi-Fi password', 仅保存:'Save only', 保存并连接:'Save and join', 可用网络:'Available networks', 手动添加:'Add manually', 已保存的网络:'Saved networks',
  待确认:'Pending', 切换中:'Switching', 设备直连:'Direct', '未获取 IP':'No IP', 未连接:'Offline', '已连接（模拟）':'Connected (preview)', 已保存:'Saved', '正在模拟连接…':'Simulating connection…',
  '扫描中…':'Scanning…', '盒子正在搜索附近的 Wi-Fi…':'Box is searching for Wi-Fi…', '输入任意 8 位测试密码':'Enter any 8 characters', '请输入 Wi-Fi 密码':'Enter Wi-Fi password', '未连接 Wi-Fi':'Not connected', '局域网 IP':'Local IP', 网关:'Gateway', '连接 Wi-Fi':'Join Wi-Fi', 断开连接:'Disconnect',
  '即将断开，30 秒后尝试重新连接':'Disconnecting. Retrying in 30 seconds.', 信号:'Signal', 需管理员配置:'Admin required', '暂时无法刷新，以下是之前发现的网络。':'Scan unavailable. Showing previous results.',
  '盒子在开启热点时未能完成扫描。':'Scan unavailable in hotspot mode.', '盒子未能完成扫描。':'Scan failed.', '未发现其他网络。':'No other networks found.', '请重新扫描。':'Scan again.', '请重试或手动添加 Wi-Fi。':'Try again or add a network manually.',
  当前连接:'Current network', 连接此网络:'Join network', 确认连接并同步:'Confirm and sync', 保留新连接:'Keep connection', '已连接新网络。':'Connected to the new network.', '切换未完成，请核对密码和信号后重试。':'Check the password and signal, then try again.',
  模拟连接成功:'Simulated connection successful', 已确认新网络:'Network confirmed', 读取失败:'Unavailable', '无法获取网络，请重新扫描。':'Network unavailable. Scan again.', 正在切换网络:'Switching networks', '无法读取，点此重试':'Tap to retry',
  '已切换，重新检测':'Check again', '盒子正在连接 Wi-Fi':'Box is joining Wi-Fi', '请保持此页面打开，连接可能会暂时中断。':'Keep this page open. The connection may drop briefly.', '请确认手机 Wi-Fi':'Check your phone’s Wi-Fi',
  '如果手机尚未连接下方网络，请在系统设置中连接。返回此页后将自动检测盒子。':'Join the network below in your phone settings. Return here to reconnect automatically.', 暂未找到盒子:'Box not found',
  '请查看盒子的网络状态。若已连接下方网络，请用手机加入同一网络，重新扫描设备配对码。若连接失败，请重新加入原网络或盒子热点。':'Check Box. If connected, join the network below and scan the pairing code again. Otherwise, rejoin the original network or hotspot.',
  '正在检测盒子，手机回连不影响盒子保存网络':'Looking for Box. Box saves Wi-Fi independently.', 本次检测超时不会断开盒子网络:'A timeout won’t disconnect Box.', '正在确认设备…':'Verifying Box…', '检测已超时，请重新打开盒子的设备入口':'Timed out. Scan the Box QR code again.',
  无法核对盒子网络:'Could not check the Box network', 已恢复原连接:'Previous connection restored', 请重新检查网络:'Check your network', '新 Wi-Fi 未确认，请检查密码和信号后重试。':'Check the Wi-Fi password and signal, then retry.', '重新选择 Wi-Fi':'Choose Wi-Fi again', 连接成功:'Connected', '已重新连接盒子，正在同步模型和场景。':'Reconnected. Syncing models and profiles.',
  关闭指南:'Close guide', 连接这台盒子:'Connect to this Box', 拍摄二维码:'Take a photo', 从相册选择:'Choose from photos', '请扫描 Raytone 设备入口二维码':'Scan the Raytone device QR code', '拍下盒子上的二维码，或从相册选择图片。':'Take a photo of the QR code or choose one from your library.',
  对准同一局域网内盒子的二维码:'Point at the QR code on a Box on your network', '实时取景不可用，请拍摄二维码或从相册选择。':'Camera preview unavailable. Take a photo or choose one from your library.', '正在识别二维码…':'Reading QR code…', '未识别二维码，请靠近后重拍':'Move closer and try again.', '无法读取图片，请重新选择':'Cannot read image. Choose another.',
  '手机和盒子连同一台路由器，盒子可用网线。':'Connect both devices to the same router. Box can use Ethernet.', '选择 Wi-Fi 并确认连接，随后自动同步模型和场景。':'Choose Wi-Fi and confirm. Models and profiles will sync automatically.', '首次用网线连接？':'Setting up via Ethernet?', 用网线首次连接:'Set up via Ethernet', 把盒子接到路由器:'Connect Box to your router',
  '用网线连接盒子和路由器的 LAN 口，手机连上该路由器的 Wi-Fi。':'Connect Box to a LAN port and join the router’s Wi-Fi on your phone.', '选择无线网络，连接成功并确认保留后再拔网线。':'Keep Ethernet connected until Wi-Fi is confirmed.', 返回连接指南:'Back to guide', 连接已中断:'Connection lost', 检查网络:'Check network',
  '确认盒子已开机，手机和盒子仍连着同一台路由器。':'Make sure Box is on and both devices use the same router.', '如果盒子的地址变了，请在路由器的设备列表中查看新地址，再用浏览器打开。':'If the address changed, find Box in your router’s device list and open the new address.', 查看连接指南:'View connection guide', '请让设备管理员在「设备」中设置盒子 Wi-Fi。':'Ask the administrator to set up Wi-Fi under Device.',
  '已连接到 Spark 服务':'Connected to Spark', '连接你的 Spark':'Connect to Spark', 设备认领码:'Device claim code', '10 位数字':'10 digits', 恢复码:'Recovery code', 用户名:'Username', 密码:'Password', 登录:'Sign in', 保存新恢复码:'Save your recovery code',
  '请把恢复码存到安全的地方。关闭此页后将无法再次查看。':'Store this code securely. You won’t see it again after closing this page.', '已保存，进入控制台':'Saved, continue', '设置你的 Spark':'Set up Spark', '设置 Wi-Fi':'Set up Wi-Fi', '为盒子选择手机所在的 Wi-Fi。使用网线时，请在确认连接成功后再拔线。':'Choose the same Wi-Fi as your phone. Keep Ethernet connected until Wi-Fi is confirmed.',
  同步设备信息:'Sync device', '自动读取盒子里的模型和场景。':'Load models and profiles from Box automatically.', '认领这台 Spark':'Claim this Spark', '设置机主密码，开启团队共享':'Set an owner password to share with your team',
  '输入随箱的设备认领码，设置机主密码。':'Enter the included claim code and set an owner password.', 认领并开始使用:'Claim and continue', '登录 Spark':'Sign in to Spark', '机主使用 owner 登录，团队成员使用自己的用户名。':'Owners sign in as owner. Team members use their own username.',
  找回机主账号:'Recover owner account', '输入保存的恢复码并设置新密码。旧登录和机主 API 密钥将失效。':'Enter your recovery code and a new password. Previous sessions and the owner API key will expire.', 重设机主密码:'Reset owner password', 加入团队:'Join team', '设置个人账号，以后可以从同一局域网登录这台 Spark。':'Create an account to access Spark on this network.', 接受邀请:'Accept invitation',
  验证设备密码:'Verify device password', '请使用 Raytone 控制台账号。系统锁屏需在盒子桌面上解锁。':'Use your Raytone account. Unlock the system on the Box desktop.', 验证并进入:'Verify and continue', 设备密码:'Device password', '设置密码（至少 8 个字符）':'Set password (8+ characters)', 返回控制台:'Back to console', 返回登录:'Back to sign-in',
};

const lookup = value => Object.hasOwn(labels, value) ? labels[value] : value;

function phrase(text) {
  if (Object.hasOwn(labels, text)) return labels[text];
  if (text.startsWith('‹')) return '‹ ' + lookup(text.slice(1).trim());
  const count = text.match(/^(\d+) 个模型(运行中)?$/);
  if (count) return `${count[1]} model${count[1] === '1' ? '' : 's'}${count[2] ? ' running' : ''}`;
  const session = text.match(/^(当前 · )?(文本|视频) · (.*)$/s);
  if (session) return `${session[1] ? 'Current · ' : ''}${lookup(session[2])} · ${session[3]}`;
  if (text.includes(' · ')) return text.split(' · ').map(phrase).join(' · ');
  return text
    .replace(/^(\d+) 个运行中$/, '$1 running')
    .replace(/^(\d+) 秒$/, '$1 s')
    .replace(/^占预计内存 (.+)$/, '$1 of estimated memory')
    .replace(/^发现 (\d+) 台附近设备$/, '$1 nearby')
    .replace(/^已连接 (\d+) 台设备$/, '$1 connected')
    .replace(/^信号 (\d+%)$/, 'Signal $1')
    .replace(/^设备地址 (.+)$/, 'Device address: $1')
    .replace(/^断开盒子与「(.+)」的连接？$/, 'Disconnect “$1” from Box?')
    .replace(/^将「(.+)」连接到盒子？$/, 'Connect “$1” to Box?')
    .replace(/^让盒子连接「(.+)」？此操作只设置盒子。.*$/, 'Connect Box to “$1”? This only changes Box. Once connected, Box saves the network. Join the same Wi-Fi on your phone.')
    .replace(/^断开 (.+)？手机将暂时无法控制盒子，30 秒后盒子会尝试重新连接。$/, 'Disconnect from “$1”? Control will pause. Box will retry in 30 seconds.')
    .replace(/^移除已保存的「(.+)」？$/, 'Forget “$1”?')
    .replace(/^(移除|配对|连接|断开) (.+)$/, (_, action, name) => `${lookup(action)} ${name}`)
    .replace(/^停止「(.+)」并启动「(.+)」？$/, (_, before, after) => `Stop ${lookup(before)} and start ${lookup(after)}?`)
    .replace(/^(启动|停止)「(.+)」？$/, (_, action, name) => `${lookup(action)} ${lookup(name)}?`)
    .replace(/^请先关闭「(.+)」，再启动「(.+)」$/, (_, before, after) => `Stop ${lookup(before)} before starting ${lookup(after)}.`)
    .replace(/^「(.+)」正在占用盒子，启动「(.+)」前需先手动停止。前往模型页查看？$/, (_, names, plan) => `Stop ${names} before starting ${lookup(plan)}. Open Models?`)
    .replace(/^(盒子在开启热点时未能完成扫描。|盒子未能完成扫描。|未发现其他网络。)(请重新扫描。|请重试或手动添加 Wi-Fi。)$/, (_, reason, next) => `${lookup(reason)} ${lookup(next)}`);
}

export function english(source) {
  if (!/\p{Script=Han}/u.test(source)) return source;
  const text = source.trim().replace(/\s+/g, ' ');
  const output = phrase(text);
  return output === text ? source : source.replace(source.trim(), () => output);
}
