# Raytone Models 静态更新源

ARM64 安装包随附 `packaging/update-source` 和 `packaging/update-signers`，安装到
`/etc/raytone-models/`。前者记录 HTTPS 清单地址，后者只包含受信任的发布公钥。
发布私钥和 OSS 凭据始终保存在仓库外。升级时检查 pacman 提示的 `.pacnew`，保留设备自定义配置。

## 构建与验证

在 ARM64 Arch 构建机上按目标版本设置 `packaging/PKGBUILD` 的 `pkgver`，
保持 `pkgrel=1`。例如 `v0.2.0-beta.5` 对应 `0.2.0beta5`。
正式版的版本排序高于同一版本的所有测试版。

```sh
(cd packaging && PKGEXT=.pkg.tar.zst makepkg)
python3 -m unittest tests.test_updates tests.test_static_updates
```

在发布机上使用 Python 3.12+ 和 OpenSSH。签名私钥默认路径为
`~/.config/raytone/update-signing/alpha/id_ed25519`，也可以传入 `--key`。
先在本地空目录生成清单。将下例文件名替换成实际构建的安装包。

```sh
./scripts/publish_oss.py packaging/raytone-models-0.2.0beta5-1-aarch64.pkg.tar.zst \
  ./tmp/models --notes '填写本次更新说明'
```

## 发布与升级

确认签名密钥匹配设备的公钥并完成测试后，使用已配置发布权限的 ossutil 2.x，
将上述命令的目标目录换成 `oss://raytoneos-ota/alpha/`。该目录是现有设备的更新渠道。
脚本先上传以 SHA-256 命名的目录中的包，再覆盖 `releases.json` 并设置
`Cache-Control: no-cache`。覆盖清单会使设备发现新版本。不要将云凭据、私钥、
模型权重或容器镜像上传到发布目录。

初次从 v0.1.x 升级需要先退出应用，在推理结束后使用 `sudo pacman -U` 手动安装
可信的新版安装包，再执行 `systemctl --user daemon-reload` 和
`systemctl --user try-restart raytone-models-router`。使用
`raytone-models update check --json` 确认版本与更新源。

自动升级默认关闭，已有用户的选择会保留。启用后，每次启动检查一次，跳过 Alpha，空闲时安装更高版本。
手动升级可选 Alpha。设备检查和安装时均验证清单签名，下载时拒绝重定向，
安装前核对大小、SHA-256、包名、版本和架构。

## 检查更新源

先运行 `raytone-models update check --json`，查看清单能否读取和验签。
再运行 `raytone-models update verify --json`，使用本机信任的公钥重新验证清单，
将清单指向的安装包下载到临时目录，核对大小、SHA-256、包名、版本和架构。
即使本机已是较新版本，也会校验源上的包。成功时返回 `"verified": true`。
该命令无需 sudo，不安装包或重启服务，退出时清理临时下载。

| 检查结果 | 处理方法 |
|---|---|
| `403 UserDisable` | 查看 [OSS 错误码 0003-00000801](https://help.aliyun.com/zh/oss/user-guide/0003-00000801)，由账号管理员核实停用原因。恢复后重新检查清单和安装包。 |
| 清单或安装包返回 403 | 分别检查两个对象的读取权限。设备使用直接 HTTPS 请求，不携带 OSS 管理凭据。 |
| 清单或安装包返回 404 | 核对发布前缀、SHA-256 目录和包名，确认先上传包再发布清单。 |
| 清单签名或安装包校验失败 | 核对发布公钥及发布物，保留签名校验，修正后重新验证。 |

设备比较应用版本时不计 Pacman 的 `pkgrel`。例如，已安装 `0.2.0-2` 的设备不会自动安装
`v0.2.0-beta.5` 或同版本的重新打包文件。发布新功能时应递增应用版本。
