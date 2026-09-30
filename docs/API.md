# 前后端与树莓派接口

基础地址 `https://cat.yhsun.cn`。详细 OpenAPI 可从后端本地 `/openapi.json` 获取。时间必须带 UTC 或时区偏移，日统计固定按 `Asia/Shanghai`，重量单位克、时长单位秒。

## 用户接口

除登录注册外，使用 `Authorization: Bearer <用户JWT>`。JWT 有效期 7 日，到期重新登录。用户名 3–40 字符，密码 8–128 字符。照片和快照同样需要认证。

| 方法 | 路径 | 内容 |
|---|---|---|
| POST | `/api/auth/register` | `{username,password}` 注册并返回 token |
| POST | `/api/auth/login` | 登录返回 `{token,user}` |
| GET | `/api/me` | 当前用户 |
| GET/POST | `/api/cats` | 猫档案列表/新增，自动分配编号 |
| PUT/DELETE | `/api/cats/{cat_id}` | 修改/归档，历史不删除 |
| POST | `/api/cats/{cat_id}/photos` | multipart 字段 `file`；JPEG/PNG，最多 5 MB、每猫 50 张 |
| GET/DELETE | `/api/photos/{photo_id}` | 查看/删除注册照片及对应特征 |
| GET | `/api/vision/status` | 模型是否存在、相似度阈值、验证状态 |
| GET/POST | `/api/devices` | 设备列表/创建，创建时一次性返回 device_token |
| POST | `/api/devices/{id}/rotate-token` | 重置设备密钥、旧密钥失效 |
| GET | `/api/devices/{id}/snapshot` | 认证 JPEG，最近 90 秒无帧则 404 |
| GET | `/api/devices/{id}/recognition` | 猫框、编号、相似度、时间和过期状态 |
| GET | `/api/cats/{id}/health?source=real&days=30` | 7–90 天健康数据/图表/预警，source=real 或 mock |
| GET | `/api/cats/{id}/events?source=real` | 最近 100 条个体访问记录 |
| POST | `/api/alerts/acknowledge` | `{key}`，持久化已查看状态 |
| GET | `/api/devices/{id}/summary?source=real` | 当日铲砂、未知访问和命令状态 |
| POST | `/api/devices/{id}/commands` | `{action:"scoop"或"stop"}`，异步、60 秒过期 |
| POST | `/api/devices/{id}/mock/seed` | 生成幂等的 22 天模拟记录，可由 ALLOW_MOCK 关闭 |

猫档案字段：`name`、`birthday`（YYYY-MM-DD/null）、`sex`（male/female/unknown）、`neutered`（boolean）、`weight_kg`（number/null）、`notes`。编号是用户内的显示编号；树莓派传输使用数据库 `cat_id`，不要将显示编号误当 cat_id。

`source` 强制将演示与真实统计分开。无有效重量用 null，不能用 0 代表传感器缺失。铲砂是设备事件，没有所属猫咪。

## 树莓派上报

使用 `Authorization: Bearer <DEVICE_TOKEN>`，服务器从密钥确定设备及其用户。无需在正文传递用户 ID。设备 token 不可用于用户档案接口。

### 心跳：POST `/api/robot/heartbeat`

建议每 10 秒：

```json
{"mode":"real","firmware":"1.0","cat_present":false,"litter_level":80}
```

未知传感器状态用 null。响应含 `{ok,time,cats:[{id,number,name}]}`，供设备获得正确猫编号映射。90 秒无心跳判离线。

### 如厕与重量：POST `/api/robot/events`

```json
{
  "event_id":"robot-a-20260930-000123",
  "kind":"elimination",
  "cat_id":1,
  "started_at":"2026-09-30T06:10:00+08:00",
  "ended_at":"2026-09-30T06:11:02+08:00",
  "clump_g":82.5,
  "source":"real",
  "confidence":0.91,
  "quality":"valid"
}
```

示例 cat_id 与时间需替换成实际值，不能盲目照抄。停留时长由起止时间计算，减少单位与数据不一致。重量是含猫砂的结团重量。

`event_id` 是持久稳定的幂等 ID，离线重传保持同一 ID 和原正文。重复相同记录返回 `duplicate:true`；同一 ID 不同正文返回 409。起止不得倒置、不得超过一天、不得超过服务器时间五分钟。

猫无法确认：`cat_id:null`、`quality:"uncertain"`；不能随意分配第一只猫。quality 还可为 `sensor_error`。低于 FACE_THRESHOLD 的 confidence 会被降级为不确定。未知或无效访问保留在设备记录中，并阻止该日用于可靠的个体少次数判断与基线。

铲砂上报：

```json
{
  "event_id":"robot-a-scoop-000031",
  "kind":"scoop",
  "cat_id":null,
  "started_at":"2026-09-30T06:13:00+08:00",
  "ended_at":"2026-09-30T06:13:10+08:00",
  "source":"real"
}
```

### 完整性：POST `/api/robot/coverage`

在一天结束、所有该日记录上传完成后提交：

```json
{"day":"2026-09-29","observed_seconds":86400,"max_gap_s":0,"source":"real"}
```

该字段必须由传感器监测有效性计算，不能把网络在线等同于正常监测。第一版工程门槛：已结束日期、有效监测 ≥23 小时、最大缺口 ≤1 小时、没有未确认/无效访问；同一用户多个设备都需有完整数据。App 当日只显示累计观察值，不进行过少访问提醒。

### 摄像头：POST `/api/robot/frame`

multipart `file` 上传 JPEG，推荐 640×480 每两秒一帧。服务器单线程识别、忙时返回 429；此接口用于识别和标注预览，实时视频另走 WebRTC。响应：

```json
{
  "faces":[{"box":[100,80,120,120],"cat_id":1,"number":1,"confidence":0.91,"state":"recognized"}],
  "time":"2026-09-30T00:10:00+00:00"
}
```

`confidence` 是特征余弦相似度，并非经过标定的正确率概率。经过多帧确认才能返回 cat_id；不满足条件是 null/state=unknown。树莓派代理在真实模式将最新结果写入 `ROBOT_DATA_DIR/recognition.json`，入盆传感器可读取并结合位置、时间确认归属。不要拿过期帧或仅某次最高相似度直接归属健康事件。

### 本地传感器队列

驱动只需向 `SENSOR_QUEUE` **逐行追加**以下格式，每行末尾换行：

```json
{"route":"/api/robot/events","payload":{"event_id":"unique-event-id","kind":"elimination","cat_id":null,"started_at":"2026-09-30T06:10:00+08:00","ended_at":"2026-09-30T06:11:02+08:00","clump_g":82.5,"quality":"uncertain"}}
```

完整性记录的 route 为 `/api/robot/coverage`。代理真实模式强制 source=real，读取偏移与待发消息写 SQLite。断网重试；无效记录写 `rejected.jsonl`，不会永久阻塞队列。源文件应保持追加，避免重新排列或用同名文件替换历史内容。

### 命令

- GET `/api/robot/commands` 轮询待处理命令。
- POST `/api/robot/commands/{id}/result`：`{status:"completed"|"rejected"|"failed",result:"说明"}`。
- 所有真实动作由设备安全互锁控制；当前真实代理明确拒绝未接入的电机命令。模拟铲砂完成后产生独立 scoop 事件。

## WebSocket 与 WebRTC

### 设备状态推送

用户连接 `wss://cat.yhsun.cn/api/ws/device/{id}`，首条消息 `{token:"用户JWT"}`，收到 ready 后接收 `telemetry`、`recognition`、`status`、`command` 消息。每 20 秒发送 `{type:"ping"}`。token 不放 URL，避免代理日志泄漏。

### 机器人信令

机器人连接 `wss://cat.yhsun.cn/api/ws/robot`，首条消息 `{token:"设备密钥"}`。成功返回 `{type:"ready",device_id}`。保持 ping，每设备仅一条机器人连接。

手机从 GET `/api/rtc/config` 获得 ICE/TURN 凭据。创建 RTCPeerConnection，添加媒体轨或 recvonly transceiver，创建 offer 并等待 ICE gathering complete。然后 POST `/api/devices/{id}/rtc/offer`：

```json
{"type":"offer","sdp":"完整含ICE候选的SDP","mode":"call"}
```

服务器将 `{type:"offer",session_id,sdp,mode,iceServers}` 通过设备 WS 发到机器人。机器人 setRemoteDescription，添加机器人媒体轨，生成并等待完整 answer，再发送：

```json
{"type":"answer","session_id":"收到的会话ID","sdp":"完整含ICE候选的SDP"}
```

手机收到 HTTP answer，setRemoteDescription 后 WebRTC 媒体直接连接或经 TURN。`mode=monitor` 时手机不采集本地媒体；`mode=call` 时采集相机与麦克风。

本版本采用完整 SDP 的 **non-trickle ICE**，不需要额外 candidate WebSocket 消息。服务器 offer 超时 30 秒，每设备只保留一条活动通话。手机每 15 秒 POST `/api/devices/{id}/rtc/keepalive` `{session_id}`；挂断 POST `/api/devices/{id}/rtc/hangup`，机器人收到对应 hangup 后关闭媒体资源。

机器人可以用现有任何 WebRTC 实现替代 Python aiortc，只需保持鉴权和 SDP 协议一致。
