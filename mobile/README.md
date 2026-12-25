# Raytone H5 实机联调

本分支的 app 和 mobile 成套交付。桌面以本机 Quickshell IPC 的 mobile 目标提供页面、布局和会话；模型、场景通过 raytone-models CLI 执行。不启动 chat_preview。只用于单用户可信局域网联调，二维码持有人可控制设备、查看会话和未发送文字。不要把二维码、entry.txt、数据库或用户数据提交到仓库。

1. 使用盒子图形登录用户，在可写目录安装本分支，保证 Python 3、Node 22+、qs、raytone-models、nmcli 可用。在 mobile 内执行 `npm ci --ignore-scripts`。
2. 在图形用户的 systemd 会话中，确保图形环境变量已导入、旧 H5 监听已停止。在仓库根目录执行 `RAYTONE_MODELS_APP="$PWD/app" bash mobile/install-session.sh wlo1`（以实际网卡名替换 wlo1）。需要 Hyprland、graphical-session.target 和 /usr/bin/raytone-models-app。只启用 raytone-mobile-gateway.service，raytone-mobile-desktop.service 不随会话启动。
3. 手机扫描 mobile/raytone-*.png。已授权的同源请求唤起或聚焦应用。设备设置不需要应用已启动。支持 192.168/16、10/8 和 172.16/12 私网。IP 变化后网关重新绑定，IP 二维码需更新。浏览器授权 8 小时，服务重启需重新扫码。停止服务、移走 entry.txt 后重启可轮换 IP 入口。
4. 验收：切到模型并改变布局；对话输入非敏感草稿，核对大屏；选择已就绪模型，发送一次短请求；返回配方。空闲设备再测试五个场景启停，不自动停止单独运行的实例。视频仅在当前会话读取 ~/Videos/Raytone 下的 MP4，不提供任意路径下载。
5. 回退：执行 `systemctl --user disable --now raytone-mobile-gateway.service`、退出本分支桌面，取消 RAYTONE_MODELS_APP 后启动原 raytone-models-app。不会自动停止模型。

发布前需要正式 HTTPS、按设备撤销授权、网络切换后的地址发现。直连使用相同桌面用户，未提供多租户隔离。当前版本支持[视频播放位置同步](../docs/SYNC-PROTOCOL.md)，原生模式下删除、编辑仍由桌面管理。对话由桌面原生归档和推理，不能同时启用旧预览共享服务。

## 固定设备二维码（4197 实机网关自动初始化）

每台盒子先设置唯一主机名并启用 Avahi，确认手机可解析 `<主机名>.local`。不要在母盘启动实机网关。`install-session.sh` 配置的 4197 网关在首次启动时自动创建本机密钥，后续启动复用，不需要手动导出。主机名无效或密钥无法创建、读取时保留 IP 配对，不覆盖异常文件。手机端无法解析 mDNS 不会触发自动回退，需单独使用当前 IP 码。

如需导出，以网关用户在 mobile 目录执行 `umask 077; node dev/device-entry.mjs 4197 > ~/Raytone-H5.png`。端口、主机名和用户状态目录保持不变，DHCP 换址后仍可扫同一码。升级后分别在热点和可信局域网验证原码，确认手机能进入 H5 并控制桌面。

固定码可控制盒子，不可公开印刷或提交。它与 IP 码独立；需撤销时停止网关，移走 `${XDG_STATE_HOME:-$HOME/.local/state}/raytone-mobile/device-4197.key`，重新生成并启动网关。不要将此文件复制到其他设备。

## 托管热点与局域网共用设备码

手机先连接盒子热点或同一局域网，再扫描同一台设备的 4197 配对码。该码包含设备授权信息，只交给可信用户，不用于加入 Wi-Fi。两种网络均需支持设备 `.local` 域名解析及客户端直连。旧的 80 端口门户不是配对码。

仅对使用 `wlo1`、网关 `192.168.50.1/24` 且启动时创建 `inet raytone_hotspot input` 的定制镜像：将 `70-pairing-4197.conf` 安装到 `/etc/systemd/system/raytone-hotspot.service.d/`，执行 `systemctl daemon-reload`，下次启动热点生效。停止热点时原服务删除专用表。4197 直连须走设备配对校验，不能套用回环门户的免登录逻辑。不要给不创建该表的普通镜像安装此文件。

## 离线配网（可选，仅限未集成热点服务的测试镜像）

已带 `raytone-hotspot.service` 的系统请保留系统热点和门户，不安装第二套热点管理器，不要用安装脚本覆盖定制的中继。热点入口使用默认 HTTP 端口时，切换后由网关告知 H5 回连端口（旧版默认 4197）。确认镜像的热点退出流程能释放专用网络规则，且回退后能恢复原热点和门户；仅在隔离测试网络验证，不要在开放热点上启用免授权设备控制。

在盒子本地、有键鼠兜底时执行 `bash mobile/install-session.sh wlo1 --hotspot`，按实际网卡替换 `wlo1`。该命令会重新安装用户网关服务。要求 NetworkManager、支持 AP 的无线网卡、dnsmasq、系统 Python 的 PyGObject 和 libnm、图形用户有创建网络配置及开启共享热点的权限。确认 `192.168.50.0/24` 不冲突，设备名独立且不超过 32 字节。已有其他热点管理服务时不要同时启用。不要在制作母盘时生成设备密码或配对码。

- 在图形用户会话启动后，保留已连接或正在连接的网络。指定网卡持续断开 25 秒后尝试预扫描，再启动独立随机密码保护的热点。不打开被禁用的无线电，不重置蓝牙。只处理断开，不因没有公网或设备隔离而踢掉已有网络。
- 本机私有目录 `${XDG_STATE_HOME:-$HOME/.local/state}/raytone-mobile/` 中的 `hotspot.png` 仅用于加入 Wi-Fi，不是 H5 授权。手机连接后保留无互联网网络，用相机扫描桌面「手机连接」中的设备码进入 H5，授权后直接进入快速启动。两种码都不要公开。此版本未配置系统自动弹出门户。
- 「设备 → Wi-Fi」中主动搜索不会主动停用热点。若网卡不支持并发扫描，最多使用 10 分钟内的开机预扫描快照，显示缓存提示，仍可手动输入。仅在确认连接后切网。盒子激活目标网络并取得受支持的局域网 IPv4 后独立保存，失败才尝试恢复原连接。手机自行加入同一网络，120 秒回连授权过期后重新扫码，不触发断网。
- 使用 `/run/raytone-hotspot` 的系统托管热点需允许网关用户非交互执行 `systemctl stop/start raytone-hotspot.service`。由原服务清理专用过滤规则、失败时重建热点和门户。普通 NetworkManager 配置仍按 UUID 恢复。
- 实机验收：已保存网络优先、无网开机、断网恢复、手机扫码、错误密码、会场隔离超时、成功后重启、蓝牙键鼠连续输入。停用自动恢复：`systemctl --user disable --now raytone-mobile-hotspot.service`，不会主动断开现有连接。不要删除正在使用的热点配置。

## 快速启动详情

点击卡片只查看详情。已同屏时，H5 向 `/api/desktop` 发送 `{"op":"page","page":"recipes","scenePreview":"daily"}`。桌面按当前场景列表校验 ID，`/api/state` 与 `/ws/state` 中的 `scenePreview` 返回当前展示的场景 ID，未展示时为 `null`。旧网关缺少该字段时仅在本机预览。不要用预览 ID 判断运行状态；只有开关确认后才发送 `scene` 启停指令。

## 蓝牙键鼠

统一镜像包含 BlueZ、python-dbus、python-gobject，桌面用户须可通过系统 D-Bus 操作本机蓝牙适配器。随 mobile/dev 和 mobile/web 一并安装，无需按设备指定 MAC。手机可通过局域网或能访问 H5 的盒子热点进入设备页；服务需监听对应接口地址。只支持盒上直连模式。搜索最长 30 秒，发现设备即可配对。按蓝牙类别、外观和图标识别键鼠；缺少分类时结合 HID 服务和名称识别。未配对设备消失后短暂保留 30 秒，需重新搜到才能配对。键盘显示码须在实体键盘输入并回车。不会设置默认代理或修改系统授权。未识别种类、需要特殊厂商程序的外设不显示。验收时分别验证配对、输入、断开及重连。
