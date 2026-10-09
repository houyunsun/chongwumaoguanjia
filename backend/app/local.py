"""Raspberry Pi setup and browser access, enabled by local configuration."""
import json
import os
from pathlib import Path
import subprocess
import threading
import urllib.request
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from .db import DATA
from .security import user

router = APIRouter()
setup_lock = threading.Lock()

@router.get('/', include_in_schema=False)
def homepage():
    return FileResponse(Path(__file__).with_name('web') / 'index.html')

@router.get('/downloads/cat-butler.apk', include_in_schema=False)
def android_package():
    filename = os.getenv('LOCAL_APK_PATH')
    if not os.getenv('LOCAL_ROBOT_ENV') or not filename or not Path(filename).is_file():
        raise HTTPException(404, '本机安卓安装包尚未配置')
    return FileResponse(filename, media_type='application/vnd.android.package-archive', filename='cat-butler-pitest.apk')

@router.get('/api/local/status')
def local_status(u=Depends(user)):
    configured = bool(os.getenv('LOCAL_ROBOT_ENV'))
    binding = DATA / '.local-device.json'
    info = json.loads(binding.read_text()) if configured and binding.exists() else {}
    return {'enabled': configured, 'device_id': info.get('device_id') if info.get('owner') == u['id'] else None,
            'camera': configured, 'microphone': configured, 'speaker': False, 'display': False,
            'sensors': False, 'motor': False}

@router.post('/api/local/connect')
def local_connect(u=Depends(user)):
    env_name = os.getenv('LOCAL_ROBOT_ENV')
    if not env_name:
        raise HTTPException(404, '此后端未启用树莓派本机配置')
    from .main import create_device, DeviceInput, owned_device, public_device
    with setup_lock:
        binding = DATA / '.local-device.json'
        if binding.exists():
            info = json.loads(binding.read_text())
            if info['owner'] != u['id']:
                raise HTTPException(409, '树莓派已绑定其他账号，请使用已绑定账号登录')
            did = info['device_id']
            owned_device(did, u['id'])
        else:
            result = create_device(DeviceInput(name='树莓派 USB 摄像头'), u)
            did = result['device']['id']
            env = Path(env_name)
            text = '\n'.join(line for line in env.read_text().splitlines() if not line.startswith('DEVICE_TOKEN='))
            tmp = env.with_suffix('.tmp')
            tmp.write_text(text + '\nDEVICE_TOKEN=' + result['device_token'] + '\n')
            tmp.chmod(0o600)
            tmp.replace(env)
            binding.write_text(json.dumps({'owner': u['id'], 'device_id': did}))
            binding.chmod(0o600)
        try:
            subprocess.run(['systemctl', '--user', 'restart', 'catbutler-robot.service'], check=True,
                           capture_output=True, timeout=10)
        except (subprocess.SubprocessError, OSError) as exc:
            raise HTTPException(503, '机器人服务未能启动，请检查本机服务日志') from exc
        return {'ok': True, 'device': public_device(owned_device(did, u['id']))}

@router.get('/api/local/live-snapshot')
def live_snapshot(u=Depends(user)):
    binding = DATA / '.local-device.json'
    if not os.getenv('LOCAL_ROBOT_ENV') or not binding.exists():
        raise HTTPException(404, '请先连接树莓派')
    if json.loads(binding.read_text())['owner'] != u['id']:
        raise HTTPException(403, '树莓派已绑定其他账号')
    try:
        with urllib.request.urlopen('http://127.0.0.1:8081/snapshot.jpg', timeout=3) as response:
            return Response(response.read(), media_type='image/jpeg', headers={'Cache-Control': 'no-store'})
    except OSError as exc:
        raise HTTPException(503, '实时检测画面暂不可用') from exc
