# Raytone H5 局域网控制台

连接盒子所在的 Wi-Fi 或盒子热点，扫描桌面的二维码，或者直接打开 `http://<hostname>.local`。扫码和输入当前 IPv4 地址都会进入快速启动页。手机不支持 mDNS 时使用 IP。桌面会显示 Wi-Fi 名称，首次访问时若手机无法连到盒子，浏览器无法加载引导页。

**同一子网的所有客户端都拥有完整的设备控制权限。** 无需登录，可查看共享会话和草稿、启停模型、操作蓝牙和更改网络。HTTP 不加密，开放热点周围的人也能接入。只在可信网络使用，勿向公网转发。网关按网卡子网和 Host 检查访问，写操作与 WebSocket 校验来源。配网回连使用的一次性票据只用于关联本次切网。

## 安装和核验

1. 出厂时为每台设备分配唯一、持久的静态主机名。建议用 1 到 32 个小写字母、数字或中划线，首尾为字母或数字。启用 Avahi，在同网客户端核实实际公告名。更改主机名会改变二维码。导出固定码可在 mobile 目录运行 `node dev/device-entry.mjs > ~/Raytone-H5.png`。
2. 安装对应的桌面应用、NetworkManager、Avahi、nftables、系统 Python、PyGObject、libnm、Node 22+ 和 Quickshell。在 mobile 目录执行 `npm ci --ignore-scripts`。
3. 软件包提供 `raytone-mobile-http@.service`。源码部署时从仓库根目录运行以下命令，按实际网卡替换 wlo1。仅选一个服务网卡。先确认该网卡上的 80 端口没有分配给其他应用。

```sh
sudo install -Dm0644 systemd/raytone-mobile-http@.service /etc/systemd/system/raytone-mobile-http@.service
sudo systemctl daemon-reload
sudo systemctl enable --now avahi-daemon.service raytone-mobile-http@wlo1.service
```

4. 在盒子桌面用户会话中从仓库根目录执行 `bash mobile/install-session.sh wlo1`。已有定制网关时先保留本地的服务配置。标准网关随图形会话启动，异常退出自动重启，DHCP 换址后重新绑定。启动页按需唤起桌面，设备设置可独立访问。
5. 用新浏览器分别打开域名和 IP，确认直接进入快速启动且无登录 Cookie。切换网络后再次扫码。卸载入口时执行 `systemctl --user disable --now raytone-mobile-gateway.service` 和 `sudo systemctl disable --now raytone-mobile-http@wlo1.service`。

外部 HTTP 入口仅转发选定网卡上的本机私网 IPv4 流量到普通用户网关 4197。旧镜像的热点门户可继续优先转发至本机中继。开发用 SSH 桥接保留单独的配对校验。不要将运行时文件、数据库或用户数据提交到仓库。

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
