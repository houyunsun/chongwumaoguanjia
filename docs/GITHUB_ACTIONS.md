# GitHub 私有仓库、自动构建与服务器部署

> 当前仓库工作流仅手动触发；上传源码不会自动部署。尚需在仓库配置 Secrets。

## 宝塔 Nginx 初始化

初始化支持 `/www/server/nginx/sbin/nginx`，使用宝塔已加载的 `/www/server/panel/vhost/nginx/*.conf` 目录。未存在同域名站点时，创建 `cat.yhsun.cn.conf`，使用 Certbot webroot 申请证书，并通过 `certbot.timer` 续期；续期成功后只重载宝塔 Nginx。不安装 Ubuntu Nginx 或使用 Certbot Nginx 插件。

已有用户管理的 `cat.yhsun.cn` 站点时，脚本仍会停止并打印配置路径，需要先针对该站点集成。创建站点前验证已有 Nginx 配置；证书申请失败时恢复该脚本修改前的站点配置。其他初始化步骤不作整体事务回滚。云安全组需要开放 TCP 80/443。

请在 Actions 中选择 **One-time Ubuntu server bootstrap → Run workflow → main**，启动新运行。旧运行的 Re-run 使用旧提交，无法获得此修复。成功后设置 `SSH_KNOWN_HOSTS` 和 `SERVER_READY`，删除 `SSH_ROOT_PASSWORD`，再运行构建部署工作流。

目标服务器：`39.106.231.33`，Ubuntu 24.04；域名：`cat.yhsun.cn`。

**当前文件是已编写并在本地校验的配置。只有 GitHub Actions 执行成功、服务器公网 HTTPS 健康检查成功后，才算完成实际部署。**

## 工作流

| 文件 | 行为 |
|---|---|
| `.github/workflows/build-deploy.yml` | main 推送/手动触发：测试并构建签名 APK；测试、构建后端 wheel 和压缩包；初始化完成后自动部署后端 |
| `.github/workflows/bootstrap-server.yml` | 手动、仅 main：一次性 root 登录，初始化部署账户、服务、Nginx、Certbot、TURN |

PR 只测试和构建调试 APK，不读取发布签名、不连接生产服务器。工作流权限默认仅 `contents: read`；官方 Actions 固定到实际查询的提交哈希。

Android：Node 22、JDK 17、SDK 35、NDK 26.1.10909125。沿用原 APK 的发布密钥；versionCode 为该构建工作流的 run_number + 1，versionName 为 `1.0.run_number`。APK 在成功运行的 Artifacts 中，保留 90 天。

后端：Python 3.12，构建 wheel 和带 SHA-256 清单的部署压缩包。服务器单进程、ONNX CPU 单线程、SQLite WAL。部署只接收 CI 中已通过测试的构建产物，不在服务器 git pull 未测试代码。

## 创建仓库及 Secrets

需先把 GitHub CLI 授权到你的账号，确认账号后，从工程根目录执行：

```bash
python3 scripts/publish-github.py --repo-name cat-butler --ssh-auth-file /安全路径/ssh-auth.json
```

私密 JSON 含 `host`、`username`、`password` 三项，服务器必须为上述 IP、首次用户为 root。不要把该文件放到仓库。脚本创建新的私有仓库，设置以下 Secrets，再推送源码；不会把签名密钥、服务器密码、数据库或照片提交到 Git。

| Secret / Variable | 用途 |
|---|---|
| `KEYSTORE_BASE64` | 原发布 keystore 的 Base64 |
| `SIGNING_PROPERTIES_BASE64` | 原签名属性的 Base64 |
| `SSH_HOST` | `39.106.231.33` |
| `SSH_PORT` | 可选，默认 22 |
| `SSH_USER` | 持续部署用户 `catdeploy` |
| `SSH_PRIVATE_KEY` | 专用 Ed25519 部署私钥 |
| `SSH_KNOWN_HOSTS` | 首次初始化之后固定的服务器公钥 |
| `SSH_ROOT_PASSWORD` | 仅首次初始化使用，成功后删除 |
| `ROBOT_DEVICE_TOKEN` | 可选，服务器模拟端的设备密钥 |
| Variable `SERVER_READY` | 初始化和固定主机密钥后设为 `true`，才启用自动部署 |

脚本通过 stdin 写 Secrets，值不出现在命令参数或日志中。发布前检查暂存文件，不允许签名目录、真实 `.env` 和数据库。签名及部署私钥位于本地 `mobile/signing/`，该目录被 Git 忽略，请私下备份。

## 第一次部署顺序

1. 创建私有仓库并配置 Secrets；首次推送会构建 APK 和后端，部署暂时跳过。
2. Actions → `One-time Ubuntu server bootstrap` → main → Run workflow。
3. 首次 SSH 若尚无固定公钥，会对用户指定 IP 使用首次信任；日志末尾输出的是服务器**公钥**。将这些行保存到 `SSH_KNOWN_HOSTS`。后续部署严格验证，不再自动接受未知主机。
4. 删除 `SSH_ROOT_PASSWORD`；将 Variable `SERVER_READY` 设为 `true`。
5. 手动运行 `Build Android and deploy backend`；等待 android、backend、deploy 均成功。
6. 访问 `https://cat.yhsun.cn/api/healthz`，其中 `release` 必须等于该次 main 的提交 SHA。安装 Actions 生成的 APK，注册使用。

之后每次推送 main 自动构建、部署。后台部署任务串行运行；若 main 已有新提交，旧构建不再覆盖新的部署目标。

## 服务器布局与回滚

- `/opt/catbutler/releases/<SHA>-<后缀>/`：每次部署独立代码及虚拟环境。
- `/opt/catbutler/current`：当前版本，原子切换。
- `/etc/catbutler/backend.env`：JWT、TURN 密钥等，持续保留。
- `/var/lib/catbutler/`：数据库、照片、模型，持续保留。
- `/var/backups/catbutler/`：部署前 SQLite 在线备份。
- `catbutler-backend.service`：以 `catbutler` 运行，127.0.0.1:8000。
- `catdeploy`：只用于上传、调用部署脚本，持续部署不使用 root 密码。

新版本启动后最多检查约一分钟；检查失败自动恢复旧代码并重启。数据库保留，不自动倒退，以免丢失部署期间新增数据。本版本表结构初始化是增量建表；以后若有不兼容迁移，必须另加迁移/恢复方案，不能把当前代码回滚当作数据库回滚。

## Certbot 与既有服务

初始化会执行 Certbot Nginx HTTP-01 申请，启用 `certbot.timer`，运行 `certbot renew --dry-run`。未指定通知邮箱时使用无邮箱 ACME 注册；以后可给 Certbot 账户补充邮箱。Nginx 插件负责续期后重载。

初始化脚本先检查 Ubuntu 版本、Nginx 来源、现有 cat.yhsun.cn 配置和 8000 端口。若遇到宝塔等自定义 Nginx、已有同域名 server 块或非默认 TURN 配置，会停止对应步骤并保留现有配置；需要先检查并做定向合并，不能盲目覆盖其他服务。

云安全组须允许 TCP 80/443/22（实际 SSH 端口）、TCP/UDP 3478、UDP 49160–49200。脚本只追加已启用 UFW 的相关媒体/HTTPS 规则，不重置安全组或启用原本关闭的 UFW。Certbot 定期 HTTP-01 续期要求公网 80 保持可达。

```bash
sudo systemctl status catbutler-backend certbot.timer coturn --no-pager
sudo certbot certificates
sudo certbot renew --dry-run
sudo journalctl -u catbutler-backend -n 80 --no-pager
```

## 服务器模拟机器人

后端上线后，App 注册账户 → 设备 → 创建设备并保存一次性密钥。将该密钥加入仓库 Secret `ROBOT_DEVICE_TOKEN`，再手动运行构建部署工作流。

部署会写 `/etc/catbutler/robot.env`、安装模拟端依赖并启动 `catbutler-robot.service`。摄像头为动态模拟画面、音频为测试音；如厕数据和铲砂命令均可模拟。没有该 Secret 时不会创建陌生设备或替用户注册账户。

真机机器人仍独立运行在树莓派；其接入方式见 `DEPLOY.md` 和 `API.md`。猫群识别与真实传感器、持续通话的验收边界见 `VALIDATION.md`。

## 后端测试与 APK Releases

CI 使用 `backend/requirements-dev.txt` 安装运行及测试依赖，包含 TestClient 必需的 httpx。

在仓库 Secrets 中设置 `KEYSTORE_BASE64`（发布 keystore 的 Base64）和 `SIGNING_PROPERTIES_BASE64`（签名属性文件的 Base64），保持与原 APK 的签名一致。两个值均不可提交到仓库。可在本地原项目目录执行：

```bash
base64 -w 0 mobile/signing/cat-butler-release.keystore
base64 -w 0 mobile/signing/signing.properties
```

手动运行构建工作流后，android 和 backend 均成功时，release 任务自动创建 `v1.0.<run_number>` Release，上传已验签 APK 和 SHA256SUMS.txt；无需另配 GitHub PAT。release 任务使用本次工作流的 GITHUB_TOKEN 和 contents:write 权限。后端 deploy 是独立任务，其成功状态不由 APK 发布代表。
