# 猫咪管家 Android App

React Native 安卓应用，配套 Python 后端和树莓派模拟/真机代理。

默认服务器：`https://cat.yhsun.cn`。APK 安装后需先部署后端，再注册账户。

GitHub 私有仓库、APK/后端自动构建与 Certbot 自动部署配置见 [GitHub Actions 说明](docs/GITHUB_ACTIONS.md)。该配置需要实际完成账号授权与服务器初始化，文件存在不代表已部署。

## 交付内容

| 目录 | 内容 |
|---|---|
| `mobile/` | React Native + TypeScript 安卓工程；本地交付含发布签名，GitHub 中从 Secrets 恢复 |
| `backend/` | FastAPI、SQLite、认证、猫档案、健康分析、设备与信令接口 |
| `robot-mock/` | 动态模拟摄像头、模拟传感器、WebRTC 对端和真机代理 |
| `models/` | 已校验的 DINOv2-small INT8 模型，24.5 MB，无需 GPU |
| `deploy/` | Ubuntu 24.04 安装脚本、systemd、Nginx、coturn 配置 |
| `docs/` | 部署、接口、健康规则、识别校准和验证说明 |
| `scripts/` | APK 构建脚本、实际 HTTP/WS/WebRTC 联通测试 |
| `.github/workflows/` | 签名 APK、后端 wheel/部署产物构建，以及一次性服务器初始化 |

树莓派本机部署与局域网 App 版本见 [本机部署说明](docs/PITEST.md)。

## 使用顺序

1. 阅读 [部署说明](docs/DEPLOY.md)，在 Ubuntu 服务器安装后端并配置现有 HTTPS。
2. 安装交付 APK，注册用户名和密码。
3. 在“设备”页创建设备，保存一次性显示的设备密钥。
4. 按部署文档配置并启动机器人模拟端。
5. “生成 22 天演示数据”，切换到“模拟数据”，查看图表、预警和铲砂次数。
6. “监控”页查看动态预览、实时视频或发起双向音视频。
7. 新建真实猫咪档案，上传清晰猫脸照片，再接入真机传感器。

## 已实现

- 用户名/密码登录注册；密码 scrypt 哈希；登录凭据存入安卓 Keychain。
- 多用户隔离、多猫自动编号、档案编辑/归档、拍照和多张图片上传。
- 猫脸检测、ONNX 特征匹配、多参考照片、陌生猫拒识、多帧投票确认与编号预览。
- 如厕频次、停留时长、含猫砂结团重量、设备铲砂次数持久化；7/30/90 天趋势。
- 论文参考区间提醒、至少 14 个完整日的个体基线、模拟/真实数据分离、提醒已查看状态。
- WebRTC 监控与双向音视频；静音、关闭/切换手机相机、挂断、超时与后台释放媒体资源。
- 设备独立认证、心跳、断线重连、事件幂等上传、机器人 SQLite 离线队列、模拟铲砂指令。

## 需要真机验证的部分

当前猫身份算法是可运行的识别原型，已接入实际模型；不能仅凭模型名称保证你的猫在各种姿态下稳定识别。猫脸检测目前主要覆盖正面猫脸。真实猫的照片、侧脸、逆光、相似毛色、遮挡与同时入盆场景须按 [识别说明](docs/RECOGNITION.md) 测试，必要时更换检测器或微调身份模型。

未识别或低置信度访问不会强制分配猫编号。结团重量不是粪便净重；健康结果是观察提醒，不是疾病诊断。真实电机控制、称重/入盆传感器驱动、树莓派音频设备和显示硬件依赖真机配置，接口与适配入口已保留。

## Android

最低 Android 7.0（API 24）；支持 ARM64、ARMv7 和 x86_64。Release APK 内置 JS 和 Hermes，可独立运行，不需要 Metro。

`mobile/signing/` 包含交付 APK 的签名密钥及密码，未来覆盖升级必须保留它。请私下备份，勿上传公开仓库。重新生成密钥会导致原安装无法直接覆盖升级。

构建：安装 JDK 17、Node.js 20/22/24、Android SDK 35 和 NDK 26.1.10909125，设置 `JAVA_HOME` / `ANDROID_HOME` 后运行 `bash scripts/build-apk.sh`。项目锁定 React Native 0.76.9、WebRTC 124.0.7 和 npm lockfile；后续升级依赖需重新执行通话和 APK 验证。

## 参考资料

- Shin et al., *Comparison of Frequency and Stay Time between Normal and Abnormal Elimination Behavior of Cats Using a Litter Box with Automatic Sensor*, J Vet Clin 2024;41:71–78，用户提供论文，DOI：<https://doi.org/10.17555/jvc.2024.41.2.71>。
- DINOv2 官方代码与模型卡：<https://github.com/facebookresearch/dinov2>。
- ONNX 转换模型：<https://huggingface.co/Xenova/dinov2-small>。
- WebRTC：<https://react-native-webrtc.github.io/handbook/>、<https://aiortc.readthedocs.io/>。
