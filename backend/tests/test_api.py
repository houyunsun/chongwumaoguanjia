import uuid
from datetime import datetime,timedelta,timezone

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import health


@pytest.fixture
def client():
    with TestClient(app) as client:yield client


def account(client):
    body={'username':'u'+uuid.uuid4().hex[:10],'password':'test-password-123'}
    response=client.post('/api/auth/register',json=body)
    assert response.status_code==201
    return {'Authorization':'Bearer '+response.json()['token']},body


def setup(client):
    h,_=account(client)
    cat=client.post('/api/cats',json={'name':'猫一'},headers=h).json()
    d=client.post('/api/devices',json={'name':'机器人'},headers=h).json()
    return h,cat,d,{'Authorization':'Bearer '+d['device_token']}


def event(cat_id=None,source='real'):
    t=datetime.now(timezone.utc)-timedelta(days=1,seconds=100)
    return {'event_id':uuid.uuid4().hex,'kind':'elimination','cat_id':cat_id,'started_at':t.isoformat(),'ended_at':(t+timedelta(seconds=60)).isoformat(),'clump_g':80,'source':source,'confidence':1}


def test_auth_ownership_and_monotonic_cat_number(client):
    h,cat,d,dh=setup(client)
    other,_=account(client)
    assert client.get(f"/api/cats/{cat['id']}/health",headers=other).status_code==404
    assert client.get(f"/api/devices/{d['device']['id']}/snapshot",headers=other).status_code==404
    assert client.put(f"/api/cats/{cat['id']}",headers=other,json={'name':'attack'}).status_code==404
    assert client.post('/api/robot/events',headers=dh,json=event(client.post('/api/cats',headers=other,json={'name':'other'}).json()['id'])).status_code==404
    assert client.delete(f"/api/cats/{cat['id']}",headers=h).status_code==200
    assert client.post('/api/cats',headers=h,json={'name':'猫二'}).json()['number']==2
    assert client.get('/api/cats').status_code==401


def test_events_idempotency_unknown_and_source_separation(client):
    h,cat,d,dh=setup(client)
    e=event(cat['id'])
    assert client.post('/api/robot/events',headers=dh,json=e).json()['duplicate'] is False
    assert client.post('/api/robot/events',headers=dh,json=e).json()['duplicate'] is True
    changed=dict(e,clump_g=99)
    assert client.post('/api/robot/events',headers=dh,json=changed).status_code==409
    assert client.post('/api/robot/events',headers=dh,json=event(None)).status_code==200
    assert client.post('/api/robot/events',headers=dh,json=event(cat['id'],'mock')).status_code==200
    real=client.get(f"/api/cats/{cat['id']}/events?source=real",headers=h).json()
    mock=client.get(f"/api/cats/{cat['id']}/events?source=mock",headers=h).json()
    assert len(real)==1 and len(mock)==1
    day=health.day_of(e['started_at'])
    assert client.post('/api/robot/coverage',headers=dh,json={'day':day,'observed_seconds':86400,'max_gap_s':0,'source':'real'}).status_code==200
    r=client.get(f"/api/cats/{cat['id']}/health",headers=h).json()
    assert next(x for x in r['days'] if x['day']==day)['complete'] is False


def test_validation_pairing_rotation_and_signalling_auth(client):
    h,cat,d,dh=setup(client)
    e=event(cat['id']);e['ended_at']=e['started_at'][:-6]
    assert client.post('/api/robot/events',headers=dh,json=e).status_code==422
    assert client.post('/api/robot/coverage',headers=dh,json={'day':health.today().isoformat(),'observed_seconds':86400,'max_gap_s':0}).status_code==422
    assert client.post('/api/robot/frame',headers=dh,files={'file':('x.jpg',b'bad','image/jpeg')}).status_code==422
    new=client.post(f"/api/devices/{d['device']['id']}/rotate-token",headers=h).json()['device_token']
    assert client.post('/api/robot/heartbeat',headers=dh,json={'mode':'mock'}).status_code==401
    assert client.post('/api/robot/heartbeat',headers={'Authorization':'Bearer '+new},json={'mode':'mock'}).status_code==200
    with client.websocket_connect('/api/ws/robot') as ws:
        ws.send_json({'token':new}); assert ws.receive_json()['type']=='ready'
        ws.send_json({'type':'ping'}); assert ws.receive_json()['type']=='pong'


def test_seed_real_isolation_and_assessment_persistence(client):
    h,cat,d,dh=setup(client)
    did=d['device']['id']
    first=client.post(f'/api/devices/{did}/mock/seed',headers=h).json()
    second=client.post(f'/api/devices/{did}/mock/seed',headers=h).json()
    assert first['new_events']>0 and second['new_events']==0
    mock=client.get(f"/api/cats/{cat['id']}/health?source=mock",headers=h).json()
    real=client.get(f"/api/cats/{cat['id']}/health?source=real",headers=h).json()
    assert mock['baseline_ready'] and mock['alerts']
    assert not real['baseline_ready'] and not real['alerts']
    a=mock['alerts'][0]
    assert client.post('/api/alerts/acknowledge',headers=h,json={'key':a['key']}).status_code==200
    again=client.get(f"/api/cats/{cat['id']}/health?source=mock",headers=h).json()
    assert next(x for x in again['alerts'] if x['key']==a['key'])['acknowledged']
    from app.db import connect
    with connect() as c: assert c.execute('SELECT COUNT(*) FROM assessments WHERE cat_id=?',(cat['id'],)).fetchone()[0]>=60

