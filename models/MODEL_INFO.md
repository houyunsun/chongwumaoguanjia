# 模型信息

- 模型：DINOv2-small INT8 ONNX，通用视觉特征，非猫身份专用模型。
- 原始项目：Meta FAIR <https://github.com/facebookresearch/dinov2>。
- 转换发布者：Xenova <https://huggingface.co/Xenova/dinov2-small>。
- 下载文件：`onnx/model_quantized.onnx`。
- 文件大小：24,451,943 bytes。
- SHA-256：`3afdc8bc63b50558d6e5770f5b799bb82455c2311183a2de43803f343a29d917`。
- 模型许可：原始 DINOv2 代码和权重 Apache-2.0；保留来源与许可，遵守各第三方组件许可。
- 注册和识别使用固定预处理与 CLS token；模型更新需要重新生成已注册照片特征。

运行 `backend/scripts/download_model.py` 可补充下载并校验；交付源代码包已包含上述模型，无 GPU 或 PyTorch 运行时依赖。
