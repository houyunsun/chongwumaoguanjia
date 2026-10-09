# 树莓派本机部署

此部署同时运行业务后端和真实机器人代理，使用树莓派 USB 摄像头与其 USB 麦克风。网页入口为 `http://10.183.1.105:8000/`，检测预览为 `http://10.183.1.105:8081/`。数据保存在 `~/catbutler-data` 与 `~/catbutler-robot-data`；四个用户服务均已设置开机启动。

安卓本机版本默认连接 `http://10.183.1.105:8000`，地址设置另支持 `http://pitest.local:8000`。只增加这两个局域网 HTTP 例外，其他服务器仍要求 HTTPS。本机与云端数据库、账号和照片独立。本机版本使用项目已有发布签名构建；可从网页登录页或 `http://10.183.1.105:8000/downloads/cat-butler.apk` 下载。

注册 / 登录后，在设备页选择“连接本机树莓派摄像头”。设备密钥由后端写入权限为 0600 的本机环境文件，不发送给浏览器。首次绑定的账号拥有该摄像头，其他账号不能重新绑定或读取其识别预览。

## 摄像头与猫识别

- `camera-preview.service` 独占 USB 摄像头并提供共享 MJPEG，避免两个程序抢占 `/dev/video0`。
- `cat-platform.service` 使用本地 MobileNet-SSD 检测猫；按位置和颜色特征做连续编号，输出带框画面。1280×720，最多约 5 个检测帧/秒。
- `catbutler-backend.service` 使用同一 MobileNet-SSD 猫检测模型，替换原 Haar 正面猫脸检测；原项目 DINOv2 离线模型继续用于参考照片与档案身份匹配。检测框覆盖猫，连续预览编号与档案编号分别显示，避免把临时跟踪号当成真实身份。
- `catbutler-robot.service` 共享原摄像头画面，上报识别帧、心跳，建立 WebRTC 连接。实时通话视频缩放为 640 宽，减少 2GB 树莓派负载。麦克风为 `plughw:CARD=Camera,DEV=0`。视频和音频共享轨道保留最新帧，避免推理或挂断阻塞时积累旧帧。

全部模型先下载到部署电脑，再传到树莓派并校验。服务没有自动下载模型的路径，页面不加载 TensorFlow.js 模型或外部 CDN。部署预览设置 `DETECT_FPS=3`，为视频通话与身份模型保留 CPU。业务后端设置 `FACE_TRACK_TTL=20`，避免树莓派推理与采样间隔导致多帧确认提前过期。

参考照片应只有一只猫，清晰包含头部与主要身体。检测模型不是猫身份模型；登记匹配仍需真实猫的独立照片和视频验证。未登记或未达到阈值时显示未知，不强制关联档案。原数据模型中的 `faces` 字段为兼容 App 保留，目前存储的是猫检测框。

## 硬件状态

已配置摄像头和其自带麦克风。用户确认尚未接入其他硬件，因此称重、入盆、猫砂余量、电机、扬声器、显示屏保持未知或未配置。不会通过相机画面伪造重量、健康事件或完整监测日。原模拟模式、22 天演示数据、离线队列、真实传感器 JSONL 接口均保留。

没有扬声器时，机器人会接收手机音频并消费媒体，不能宣称已经实际播放。没有屏幕时同理。浏览器 HTTP 页面可接收 WebRTC 视频与音频；浏览器发送相机 / 麦克风要求可信 HTTPS，局域网双向通话使用安卓 App。公网访问需另行配置入口与 TURN，此部署提供局域网访问。

## 管理

```bash
systemctl --user status camera-preview cat-platform catbutler-backend catbutler-robot
systemctl --user restart catbutler-backend catbutler-robot
journalctl --user -u catbutler-robot -n 60
curl http://127.0.0.1:8000/api/healthz
```

环境文件：`~/catbutler/backend.env`、`~/catbutler/robot.env`。模型：`~/catbutler/models/`。保留环境文件、数据库和照片后再更新程序；不要覆盖本机绑定文件或设备密钥。
