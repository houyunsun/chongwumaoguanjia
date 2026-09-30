#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../mobile"
if [[ -z ${ANDROID_HOME:-} && -z ${ANDROID_SDK_ROOT:-} ]]; then echo '请设置 ANDROID_HOME 或 ANDROID_SDK_ROOT'; exit 1; fi
if [[ ! -f signing/cat-butler-release.keystore ]]; then echo '缺少交付签名密钥，请恢复 signing 文件夹'; exit 1; fi
npm ci --no-audit --no-fund
npm run typecheck
cd android
./gradlew clean assembleRelease -PreactNativeArchitectures=arm64-v8a,armeabi-v7a,x86_64 --console=plain
echo 'APK: mobile/android/app/build/outputs/apk/release/app-release.apk'
