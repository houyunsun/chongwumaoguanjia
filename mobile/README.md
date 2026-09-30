# React Native 安卓应用

主要界面：`App.tsx`；网络与会话：`src/api.ts`；图表：`src/Chart.tsx`；双向音视频：`src/Video.tsx`。

安卓工程：`android/`，包名 `cn.yhsun.catbutler`。完整部署和构建步骤见项目根目录 README 与 `../docs/DEPLOY.md`。

```bash
npm ci
npm run typecheck
npm run lint -- --quiet
npm test -- --runInBand
```

设置 JDK 17、Android SDK 35 与 NDK 26.1.10909125 后：

```bash
cd android
./gradlew clean assembleRelease -PreactNativeArchitectures=arm64-v8a,armeabi-v7a,x86_64
```

发布签名材料位于 `signing/`，用于未来覆盖升级。App 初始后端地址为 `https://cat.yhsun.cn`，可在登录页修改；外网地址要求 HTTPS，模拟器可使用 `http://10.0.2.2:8000`。

本项目只交付和验证 Android，不包含 iOS 交付承诺。
