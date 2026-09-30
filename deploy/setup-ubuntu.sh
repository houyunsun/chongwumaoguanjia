#!/usr/bin/env bash
set -euo pipefail
if [[ $EUID -ne 0 ]]; then echo '请使用 sudo 执行'; exit 1; fi
if [[ ! -f /opt/catbutler/backend/app/main.py ]]; then echo '请先将项目解压到 /opt/catbutler'; exit 1; fi
apt-get update
apt-get install -y python3-venv python3-pip nginx coturn ffmpeg
id catbutler >/dev/null 2>&1 || useradd --system --home /var/lib/catbutler --shell /usr/sbin/nologin catbutler
install -d -o catbutler -g catbutler /var/lib/catbutler /var/lib/catbutler/models /var/lib/catbutler-robot
python3 -m venv /opt/catbutler/backend/.venv
/opt/catbutler/backend/.venv/bin/pip install -r /opt/catbutler/backend/requirements.txt
python3 -m venv /opt/catbutler/robot-mock/.venv
/opt/catbutler/robot-mock/.venv/bin/pip install -r /opt/catbutler/robot-mock/requirements.txt
if [[ -f /opt/catbutler/models/dinov2-small-int8.onnx ]]; then
  install -o catbutler -g catbutler -m 644 /opt/catbutler/models/dinov2-small-int8.onnx /var/lib/catbutler/models/dinov2-small-int8.onnx
else
  DATA_DIR=/var/lib/catbutler /opt/catbutler/backend/.venv/bin/python /opt/catbutler/backend/scripts/download_model.py
  chown -R catbutler:catbutler /var/lib/catbutler/models
fi
python3 - <<'PY'
from pathlib import Path
import secrets
p=Path('/opt/catbutler/deploy/backend.env')
if not p.exists():
    text=p.with_suffix('.env.example').read_text()
    text=text.replace('replace-with-at-least-32-random-characters',secrets.token_urlsafe(48)).replace('replace-with-a-random-shared-secret',secrets.token_urlsafe(48))
    p.write_text(text);p.chmod(0o600)
PY
install -m 644 /opt/catbutler/deploy/catbutler-backend.service /etc/systemd/system/catbutler-backend.service
install -m 644 /opt/catbutler/deploy/catbutler-robot.service /etc/systemd/system/catbutler-robot.service
systemctl daemon-reload
systemctl enable --now catbutler-backend
echo '后端已启动。下一步：配置现有 HTTPS Nginx、TURN、robot.env，详见 docs/DEPLOY.md。'
echo '本脚本不会替换已有 Nginx 虚拟主机或 coturn 配置。'

