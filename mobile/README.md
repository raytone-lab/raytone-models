# Raytone H5 实机联调

本分支的 app 和 mobile 成套交付。桌面以本机 Quickshell IPC 的 mobile 目标提供页面、布局和会话；模型、场景通过 raytone-models CLI 执行。不启动 chat_preview。只用于单用户可信局域网联调，二维码持有人可控制设备、查看会话和未发送文字。不要把二维码、entry.txt、数据库或用户数据提交到仓库。

1. 使用盒子图形登录用户，在可写目录安装本分支，保证 Python 3、Node 22+、qs、raytone-models、nmcli 可用。在 mobile 内执行 `npm ci --ignore-scripts`。
2. 先保存工作并关闭旧版桌面窗口。仓库根目录 `export RAYTONE_MODELS_APP="$PWD/app"`，执行 `raytone-models-app`。不要启动第二份窗口。另一个终端使用相同环境和 WAYLAND_DISPLAY。
3. 在仓库根目录运行 `mobile/start-box.sh <盒子局域网IPv4> 4197`。当前限 192.168.x.x。手机在同一可达网络扫描 mobile/raytone-*.png。切换地址需重新启动并更换二维码。浏览器授权 8 小时。停止服务并移走 entry.txt 后重启可轮换入口。
4. 验收：切到模型并改变布局；对话输入非敏感草稿，核对大屏；选择已就绪模型，发送一次短请求；返回配方。空闲设备再测试五个场景启停，不自动停止单独运行的实例。视频仅在当前会话读取 ~/Videos/Raytone 下的 MP4，不提供任意路径下载。
5. 回退：停止 H5、退出本分支桌面，取消 RAYTONE_MODELS_APP 后启动原 raytone-models-app。不会自动停止模型。此版不修改系统自启动。

发布前需要正式 HTTPS、按设备撤销授权、开机服务及网络切换后的地址发现。直连使用相同桌面用户，未提供多租户隔离。视频播放位置、删除、编辑未开放。对话由桌面原生归档和推理，不能同时启用旧预览共享服务。
