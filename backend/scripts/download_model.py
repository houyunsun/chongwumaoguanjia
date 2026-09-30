"""固定校验值的 ONNX 模型下载。可在联网电脑下载后复制到服务器。"""
import hashlib
import os
import sys
import urllib.request
from pathlib import Path

URL='https://huggingface.co/Xenova/dinov2-small/resolve/main/onnx/model_quantized.onnx'
SHA256='3afdc8bc63b50558d6e5770f5b799bb82455c2311183a2de43803f343a29d917'
target=Path(sys.argv[1]) if len(sys.argv)>1 else Path(os.getenv('DATA_DIR','./data'))/'models/dinov2-small-int8.onnx'
target.parent.mkdir(parents=True,exist_ok=True)
if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest()==SHA256:
    print('识别模型已就绪');sys.exit(0)
temporary=target.with_suffix('.download')
try:
    with urllib.request.urlopen(URL,timeout=60) as response,temporary.open('wb') as f:
        while chunk:=response.read(1024*1024):f.write(chunk)
    if hashlib.sha256(temporary.read_bytes()).hexdigest()!=SHA256:
        raise RuntimeError('模型校验失败；上游文件可能改变，请勿直接使用')
    temporary.replace(target);print(f'模型下载完成：{target}（INT8，24.5 MB）')
finally:
    temporary.unlink(missing_ok=True)
