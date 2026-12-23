# 桌面与 H5 成套部署

面向单用户、可信局域网联调。以 `release/v0.2.0` 的同一个提交部署 `app/`、`core/` 与 `mobile/`，不使用预览后端。网关和桌面须属于同一图形用户，且 `RAYTONE_MODELS_APP` 必须指向同一个应用目录。

1. 记录当前提交、系统包版本和两个 `raytone-mobile-*` 用户服务的配置及覆盖文件。保留旧安装目录、签名目录、会话和视频。等待模型切换和生成结束。不要把配对入口、二维码、数据库或设备配置提交到 Git。
2. 在目标平台检查 `packaging/PKGBUILD` 版本，执行 `cd packaging && makepkg` 构建桌面包。按设备发布流程安装，避免降级。Python 包已移到 `core/`，CLI、helper 和更新器要成套安装；不要只覆盖旧包中的 Python 目录。外部命令仍为 `raytone-models`。
3. 按 [H5 安装说明](../mobile/README.md) 安装网关依赖和用户服务。已有安装应先核对网卡、端口、服务覆盖文件、运行目录及数据，避免重复启动。不要在运行中的目录重装依赖。切换版本后重启桌面和网关；网关重启可能需要手机重新扫码。
4. `systemctl --user is-active raytone-mobile-gateway` 核对网关。手机唤起桌面后，核对 `raytone-mobile-desktop` 和 `/api/state` 的 `desktopLinked`。验收两端导航、列表布局、场景进度、输入及选区、文本/视频生成和播放互控，再确认 Wi-Fi 和蓝牙入口。网络切换需在具备本机控制权时单独测试。
5. 回滚时恢复配套版本和用户服务配置，执行 `systemctl --user daemon-reload`，再启动原服务。不要用旧目录覆盖新生成的会话和媒体。

## 回归检查

在仓库根目录运行。浏览器测试需要 Playwright Chromium；桌面测试需要 PySide6，视频测试依赖 FFmpeg。配网测试需要 Linux 的 PyGObject 和 libnm，使用模拟连接，不更改实际网络。

```sh
python3 -m unittest discover -s tests
python3 tests/ui/check_quick_start.py
python3 tests/ui/check_native_chat.py
node --test tests/integration/*.cjs mobile/tests/*.test.mjs
python3 mobile/tests/wifi_switch_test.py
```
