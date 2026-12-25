# 开机 Wi-Fi 热点

Raytone Models 安装后，在下次开机时由 `raytone-hotspot.service` 开启一次免密码热点。SSID 是设备的静态主机名，例如 `raytone-ad05`，限 1 到 32 字节。用户在系统 Wi-Fi 菜单中关闭热点或连接其他网络后，本次开机期间不会自动重新开启。

服务只调用 NetworkManager。它打开无线电，等待 NetworkManager 完成启动，创建仅本次启动有效的 AP 配置，按新 UUID 激活后退出。配置禁用自动连接，使用 `ipv4.method shared`。地址、DHCP、DNS 和网络共享由 NetworkManager 决定。Arch 的共享模式需要相应依赖，Raytone 不单独启动网络守护进程或配置防火墙。

**这是开放网络。** 附近设备无需密码即可加入，可能使用盒子的上行网络或访问对热点网卡开放的服务。不要依赖旧版热点的端口限制。

## H5 配网目标流程

```mermaid
flowchart TD
    A[系统启动] --> B["开启免密码热点<br/>raytone-ad05"]
    B --> C[手机扫码连接热点]
    C --> D["自动打开 H5<br/>http://raytone-ad05.local/"]
    D --> E[手机与 Spark 交互]
    E --> F["在 H5 设置目标 Wi-Fi<br/>raytone-onsite-wifi"]
    F --> G[H5 服务关闭热点并连接目标 Wi-Fi]
    G --> H{连接成功？}
    H -->|是| I[保持目标 Wi-Fi 连接]
    H -->|否| B

    style B fill:#DBEAFE,stroke:#3B82F6,color:#172554
    style E fill:#EDE9FE,stroke:#8B5CF6,color:#2E1065
    style H fill:#FEF3C7,stroke:#F59E0B,color:#451A03
    style I fill:#DCFCE7,stroke:#22C55E,color:#052E16
```

仅在 H5 配网失败时恢复热点。用户通过系统菜单手动关闭热点后，热点保持关闭。

## 安装与兼容性

- 使用 Raytone Models 的 Arch 包。安装、升级和卸载只调整下次启动配置，不切换当前网络。卸载后，当前临时热点可在系统菜单中关闭，重启后不再创建。
- 从旧版升级时，安装脚本按文件摘要识别独立安装的旧服务、开放模式配置和旧脚本。用户修改过的服务或屏蔽设置会保留。检查 `systemctl cat raytone-hotspot.service` 确认没有本地覆盖。已保存的 Wi-Fi 配置保持原样。
- H5、桌面二维码和设备配对由独立的 [移动网关](../mobile/README.md) 负责。使用网关实际生成的地址。原有的 `192.168.50.1`、80 端口转发、自动弹页和免扫码入口不再由热点提供。7735 的临时免扫码配置依赖旧地址与端口转发，迁移后需用网关配对码验证。

## 验收

1. 安装前后用 `nmcli connection show --active` 确认当前网络未切换。确认有本机或有线管理通道再重启。
2. 手机连接以主机名命名的免密码热点，确认自动获得 IP。用 `nmcli device show` 核对实际网关地址。
3. `systemctl show raytone-hotspot.service -p SubState -p MainPID -p Result` 应显示 `exited`、`0` 和 `success`。服务不跟踪后续热点状态。
4. 通过系统 Wi-Fi 菜单关闭热点，连接其他 Wi-Fi，验证可上网且热点没有自行恢复。下次重启后再验证一次。

离线回归测试可运行 `python3 -m unittest discover -s tests -p test_hotspot.py`。
