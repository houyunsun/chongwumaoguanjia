import json
from pathlib import Path
import uuid
from unittest.mock import Mock
from fastapi.testclient import TestClient
from app.main import app
from app import local


def account(client):
    response=client.post('/api/auth/register',json={'username':'local'+uuid.uuid4().hex[:12], 'password':'local-test-password'})
    assert response.status_code==201
    return {'Authorization':'Bearer '+response.json()['token']}


def test_local_pairing_requires_auth_and_preserves_owner(tmp_path,monkeypatch):
    env=tmp_path/'robot.env'
    env.write_text('API_BASE=http://127.0.0.1:8000\nROBOT_MODE=real\n')
    monkeypatch.setenv('LOCAL_ROBOT_ENV',str(env))
    monkeypatch.setattr(local,'DATA',tmp_path)
    restart=Mock()
    monkeypatch.setattr(local.subprocess,'run',restart)
    with TestClient(app) as client:
        assert client.post('/api/local/connect').status_code==401
        owner=account(client);other=account(client)
        first=client.post('/api/local/connect',headers=owner)
        assert first.status_code==200
        did=first.json()['device']['id']
        token=env.read_text().split('DEVICE_TOKEN=')[1].strip()
        assert len(token)>=32
        assert env.stat().st_mode&0o777==0o600
        assert client.post('/api/robot/heartbeat',headers={'Authorization':'Bearer '+token},json={'mode':'real'}).status_code==200
        again=client.post('/api/local/connect',headers=owner)
        assert again.status_code==200 and again.json()['device']['id']==did
        assert client.post('/api/local/connect',headers=other).status_code==409
        assert client.get('/api/local/status',headers=other).json()['device_id'] is None
        assert client.get('/api/local/live-snapshot',headers=other).status_code==403
        assert restart.call_count==2


def test_local_pairing_disabled_without_configuration(monkeypatch):
    monkeypatch.delenv('LOCAL_ROBOT_ENV',raising=False)
    with TestClient(app) as client:
        owner=account(client)
        assert client.get('/api/local/status',headers=owner).json()['enabled'] is False
        assert client.post('/api/local/connect',headers=owner).status_code==404
