# Ubuntu 24.04 部署方法

GitHub Actions 自动部署、首次 root 初始化和 Certbot 证书自动申请/续期，使用 [GITHUB_ACTIONS.md](GITHUB_ACTIONS.md)。以下是原手工部署方式；不要与 Actions 的 `/opt/catbutler/current` 目录布局混用。

目标域名 `cat.yhsun.cn`，已有 HTTPS 证书。以下步骤在你的服务器执行；交付时没有远程登录服务器或修改已有站点。

项目按 2 核无 GPU 服务器设计：后端仅一个进程，ONNX 单线程、SQLite WAL；视频优先点对点，必要时通过 TURN 转发。第一版建议单机器人、单路视频 640×480 / 15 fps。真实服务器内存、CPU 和视频带宽仍需监测。

## 1. 放置工程与安装

将源码压缩包上传服务器并解压，使路径为：

```text
/opt/catbutler/backend/app/main.py
/opt/catbutler/robot-mock/robot.py
/opt/catbutler/models/dinov2-small-int8.onnx
```

例如源码 ZIP 内顶层目录为 `cat-butler`：

```bash
sudo apt-get update
sudo apt-get install -y unzip
unzip cat-butler-source.zip
sudo mv cat-butler /opt/catbutler
sudo bash /opt/catbutler/deploy/setup-ubuntu.sh
```

脚本安装 Python venv、Nginx、coturn、FFmpeg 和依赖，创建非 root 服务用户，复制模型，生成独立的 JWT/TURN 随机密钥，启动后端。不会替换已有 Nginx 虚拟主机和 TURN 配置。

后端状态检查：

```bash
sudo systemctl status catbutler-backend --no-pager
curl http://127.0.0.1:8000/api/healthz
sudo journalctl -u catbutler-backend -n 60 --no-pager
```

生产配置：`/opt/catbutler/deploy/backend.env`。密码和 token 不应出现在日志或公开截图中。

数据库、照片、模型：`/var/lib/catbutler/`。后端服务只允许写该目录。**必须保持 `--workers 1`**：视频信令会话和最新帧在单进程内管理，不能直接增加 worker 数。

## 2. 接入已有 HTTPS Nginx

找到 `server_name cat.yhsun.cn` 且监听 443 的现有 server 块，在其中加入：

```nginx
include /opt/catbutler/deploy/nginx-api.conf;
```

保留现有 `ssl_certificate`、`ssl_certificate_key` 和其他站点配置。若已有 `/api/` location，先合并，不能重复定义。

```bash
sudo nginx -t
sudo systemctl reload nginx
curl https://cat.yhsun.cn/api/healthz
```

必须得到 `{"ok":true,...}`。App 默认即访问该域名。后台仅监听 127.0.0.1:8000，不需要开放公网 8000。

本地开发文档地址是 `http://127.0.0.1:8000/docs`；Nginx 示例默认不对外暴露 `/docs`。

## 3. TURN 与公网视频

HTTPS 负责 API/信令；WebRTC 媒体另需 ICE 网络连通。仅配置 HTTPS 证书并不能保证手机 4G/5G 与树莓派之间通话。

确认服务器未有正在使用的 coturn 配置后执行：

```bash
sudo python3 /opt/catbutler/deploy/configure-turn.py
sudo systemctl enable coturn
```

该命令备份旧 `/etc/turnserver.conf`，再以 `backend.env` 中的 `TURN_SECRET` 生成配置。不要给 App 写死 TURN 静态用户名密码；API 会生成有效期一小时的临时凭据。

云服务器如果网卡只有内网 IP、通过 NAT 获得公网 IP，编辑 `/etc/turnserver.conf`，加入实际映射：

```ini
external-ip=实际公网IPv4/实际内网IPv4
```

若网卡直接持有公网地址，通常不需该映射。`cat.yhsun.cn` 的 A 记录必须指向此 TURN 服务器；如果存在错误的 AAAA 记录，应修正 IPv6 路由或移除错误记录。

在云安全组和服务器防火墙中允许：

| 端口 | 用途 |
|---|---|
| TCP 443 | HTTPS、WebSocket 信令 |
| TCP/UDP 3478 | TURN/STUN |
| UDP 49160–49200 | TURN 媒体中继 |

如果使用 UFW 且已有规则管理习惯，可增加：

```bash
sudo ufw allow 3478/tcp
sudo ufw allow 3478/udp
sudo ufw allow 49160:49200/udp
sudo systemctl restart coturn
sudo systemctl restart catbutler-backend
sudo journalctl -u coturn -n 50 --no-pager
```

不要直接重置 UFW 或已有安全组。示例包含鉴权、配额和内网目标限制，避免开放无鉴权中继。若网络完全禁用 UDP，当前方案的可靠性还需测试；可另配 TURN/TLS 5349，或独立媒体域名的 443 中继，避免与现有 HTTPS 服务占用冲突。

## 4. 注册、设备与模拟端

1. 安装 APK，在 `cat.yhsun.cn` 后端注册账户。
2. “设备” → “创建设备并获取密钥”。保存 `DEVICE_TOKEN`（不是用户登录 token）。
3. 在服务器配置模拟端：

```bash
sudo cp /opt/catbutler/deploy/robot.env.example /opt/catbutler/deploy/robot.env
sudo chmod 600 /opt/catbutler/deploy/robot.env
sudo nano /opt/catbutler/deploy/robot.env
```

填入：

```ini
API_BASE=https://cat.yhsun.cn
DEVICE_TOKEN=App中一次性显示的设备密钥
ROBOT_MODE=mock
ROBOT_DATA_DIR=/var/lib/catbutler-robot
FRAME_INTERVAL=2
MOCK_EVENT_SECONDS=120
```

启动：

```bash
sudo systemctl enable --now catbutler-robot
sudo journalctl -u catbutler-robot -n 50 --no-pager
```

App 设备应显示“在线、通话端已连接、模拟端”。点击“生成 22 天演示数据”，当前统计切换到“模拟数据”。没有猫档案时会创建两只演示猫；已有档案时只增加其模拟记录。种子记录重复点击不会重复累加。

模拟端提供：

- 动态卡通摄像头画面，明确标注 MOCK；不伪造真实猫识别成功。
- 大约每两分钟产生随机如厕时长和结团重量。
- 模拟铲砂命令、铲砂计数、心跳和设备状态。
- WebRTC 视频、440 Hz 测试音，并实际接收手机音视频。
- 演示数据中包含一天频繁如厕和缩短停留的异常，便于查看提醒。

在监控页打开“实时监控”或“双向音视频通话”。模拟测试音可用手机音量键调节；通话需要手机相机和麦克风权限。

## 5. 接入树莓派 4B / 2GB

业务后端仍在服务器。将 `robot-mock/` 放到树莓派，使用 Raspberry Pi OS 64 位或 Ubuntu 64 位、Python 3.11/3.12。建议先用 V4L2 USB 摄像头和 ALSA USB 声卡；CSI 摄像头若只提供 libcamera/Picamera2，需要将 `real_camera()` 改为其图像采集适配，不能直接假设为 `/dev/video0`。

```bash
sudo apt-get install -y python3-venv ffmpeg v4l-utils alsa-utils
cd robot-mock
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
v4l2-ctl --list-devices
arecord -l
aplay -l
```

在代理环境变量中设置：

```ini
API_BASE=https://cat.yhsun.cn
DEVICE_TOKEN=该设备的连接密钥
ROBOT_MODE=real
ROBOT_DATA_DIR=/home/pi/catbutler-data
CAMERA_DEVICE=/dev/video0
CAMERA_FORMAT=v4l2
AUDIO_INPUT=default
AUDIO_OUTPUT=default
# 有显示屏且 FFmpeg 支持 fbdev 时可配置：
# VIDEO_OUTPUT=/dev/fb0
SENSOR_QUEUE=/home/pi/catbutler-data/sensor.jsonl
FRAME_INTERVAL=2
```

代理真实摄像头通过 MediaRelay 同时供快照采集和 WebRTC 使用。手机画面/声音可分别写入配置的显示设备和 ALSA 输出；未配置输出时会接收并消费媒体，不宣称实际扬声器或显示屏可用。

将用户加入摄像头、声卡对应的 `video`/`audio` 组，授予必要设备权限。配套 server 模拟端 systemd 的 `ProtectHome=true` 不适用于上述 `/home/pi` 路径，需在树莓派另建服务，将 User、WorkingDirectory、EnvironmentFile、ExecStart 与 ReadWritePaths 改成实际路径，并允许相应硬件设备访问。

启动前可在 shell 加载自己配置的、可信的环境文件：

```bash
set -a
source ./robot.env
set +a
.venv/bin/python robot.py
```

称重、进出盆和结团区分等硬件驱动在真机程序中写入 JSONL 队列，格式见 [接口说明](API.md)。代理提供 SQLite 离线缓存、重试和完整性上报入口。**不能由心跳直接推断完整一天的监测**；真实传感器程序必须上报当天完整性，才启用过少访问判断及个体基线。

真实电机驱动与“猫仍在盆内”的安全互锁尚未确定，真机代理明确拒绝电机动作。App 仅在模拟模式展示模拟铲砂按钮。真实驱动接入后需要以硬件互锁为前提执行。

## 6. 备份、更新与排错

SQLite 备份建议使用在线备份而非只复制 `.sqlite3`（WAL 文件可能含最近数据）：

```bash
sudo apt-get install -y sqlite3
sudo mkdir -p /opt/catbutler-backups
sudo sqlite3 /var/lib/catbutler/catbutler.sqlite3 ".backup '/opt/catbutler-backups/catbutler.sqlite3'"
```

同时备份 `/var/lib/catbutler/photos/`、`deploy/backend.env` 和安卓 `mobile/signing/`。不要公开数据库、照片或密钥。

更新代码后保留数据库和环境文件，更新 venv 依赖，再 `sudo systemctl restart catbutler-backend catbutler-robot`。App 覆盖升级保持签名密钥，并增加 `versionCode`。

| 现象 | 检查 |
|---|---|
| 注册提示无法连接 | `curl https://cat.yhsun.cn/api/healthz`、证书链、Nginx `/api/` 转发 |
| 设备离线 | `DEVICE_TOKEN` 是否已重置、robot 服务日志、网络 |
| 预览可用但通话黑屏 | 机器人信令是否连接、TURN_SECRET 一致、云安全组 UDP 中继、external-ip |
| 未建立个体基线 | 是否选择正确来源，已结束的完整有效监测是否达 14 日，是否有未知访问 |
| 照片无法上传 | 模型是否已安装；是否只有一只清晰正面猫；图片大小不超过 5 MB |
| 猫编号不稳定 | 参考照片数量、场景差异、FACE_THRESHOLD/FACE_MARGIN；按识别测试说明标定 |
