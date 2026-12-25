# 开机 Wi-Fi 热点

开机时，`raytone-hotspot-boot.service` 在 NetworkManager 启动后执行一次检查，其他服务可以同时启动。

- Wi-Fi 已连接或热点已在运行时，直接退出。检查本地 Wi-Fi 连接状态，无需访问互联网。
- 没有保存过客户端 Wi-Fi 时等 5 秒，有历史配置时最多等 30 秒。保存的 AP 配置不计入客户端网络。
- 等待期间一旦连上就退出。到期复查仍未连接时，调用一次 `raytone-hotspot.service` 创建热点。检查结束后没有后台监控，运行中断网或手动关闭热点都不会重新触发。

软件包创建以静态主机名命名的免密码热点，例如 `raytone-ad05`，限 1 到 32 字节。临时 AP 配置禁用自动连接，使用 `ipv4.method shared`，由 NetworkManager 管理地址、DHCP、DNS 和网络共享。手机配网失败时，配网模块直接恢复原连接或启动托管热点，无需重复开机等待。

**这是开放网络。** 附近设备无需密码即可加入，可能使用盒子的上行网络或访问对热点网卡开放的服务。不要依赖旧版热点的端口限制。

## H5 配网目标流程

```mermaid
flowchart TD
    A[系统启动] --> S{有已保存的 Wi-Fi？}
    S -->|有| X[最多等 30 秒]
    S -->|无| Y[最多等 5 秒]
    X --> W{已连接 Wi-Fi？}
    Y --> W
    W -->|是| Z[结束检测]
    W -->|否| B["开启免密码热点<br/>raytone-ad05"]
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
2. 分别验证有可用 Wi-Fi、只有不可用的历史网络、无历史网络三种情况。用 `journalctl -b -u raytone-hotspot-boot.service` 检查判断结果。
3. 热点启动后，手机连接热点并确认自动获得 IP。测试一次错误密码，确认恢复热点。
4. `systemctl show raytone-hotspot-boot.service -p SubState -p MainPID -p Result` 应显示 `exited`、`0` 和 `success`。服务不跟踪后续热点状态。
5. 通过系统 Wi-Fi 菜单关闭热点，连接其他 Wi-Fi，验证可上网且热点没有自行恢复。下次重启后再验证一次。

离线回归测试可运行 `python3 -m unittest discover -s tests -p test_hotspot.py`。
