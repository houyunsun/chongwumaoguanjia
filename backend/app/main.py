import asyncio
import base64
import hashlib
import hmac
import io
import json
import os
import secrets
import sqlite3
import time
import uuid
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, File, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator, model_validator
from starlette.concurrency import run_in_threadpool

from . import health
from .db import DATA, connect, init
from .security import user, device, user_from_token, token_for, password_hash, password_ok
from .vision import vision


def now():
    return datetime.now(timezone.utc).isoformat()


@asynccontextmanager
async def lifespan(app):
    init()
    yield
    for ws in list(robots.values()):
        await ws.close()


app = FastAPI(title='猫咪管家 API', version='1.0.0', lifespan=lifespan)
from .local import router as local_router
app.include_router(local_router)
robots = {}
watchers = defaultdict(set)
pending = {}
calls = {}
frames = {}
frame_busy = set()
rate_buckets = defaultdict(deque)


def rate_limit(key, limit, seconds):
    q = rate_buckets[key]; t = time.monotonic()
    while q and q[0] < t-seconds: q.popleft()
    if len(q) >= limit: raise HTTPException(429, '请求过于频繁，请稍后重试')
    q.append(t)
    if len(rate_buckets)>10000:
        for k in list(rate_buckets):
            if not rate_buckets[k] or rate_buckets[k][-1]<t-3600: rate_buckets.pop(k,None)


async def publish(did, payload):
    for ws in list(watchers[did]):
        try: await asyncio.wait_for(ws.send_json(payload), timeout=2)
        except Exception: watchers[did].discard(ws)


def owned_device(did, uid):
    with connect() as c: row = c.execute('SELECT * FROM devices WHERE id=? AND owner=?', (did,uid)).fetchone()
    if row is None: raise HTTPException(404, '设备不存在')
    return dict(row)


def owned_cat(cid, uid):
    with connect() as c: row=c.execute('SELECT * FROM cats WHERE id=? AND owner=?', (cid,uid)).fetchone()
    if row is None: raise HTTPException(404, '猫咪档案不存在')
    return dict(row)


class Credentials(BaseModel):
    username: str = Field(min_length=3,max_length=40,pattern=r'^[\w\u4e00-\u9fff.-]+$')
    password: str = Field(min_length=8,max_length=128)


@app.get('/api/healthz')
def healthz():
    return {'ok':True,'version':'1.0.0','release':os.getenv('CATBUTLER_RELEASE','local'),'time':now()}


@app.post('/api/auth/register',status_code=201)
def register(body: Credentials, request: Request):
    rate_limit(('register', request.client.host), 10, 3600)
    hashed=password_hash(body.password)
    try:
        with connect() as c:
            cur=c.execute('INSERT INTO users(username,password) VALUES(?,?)',(body.username,hashed))
            uid=cur.lastrowid
    except sqlite3.IntegrityError: raise HTTPException(409,'用户名已被使用')
    return {'token':token_for(uid),'user':{'id':uid,'username':body.username}}


@app.post('/api/auth/login')
def login(body: Credentials, request: Request):
    rate_limit(('login',request.client.host),20,300)
    with connect() as c: row=c.execute('SELECT * FROM users WHERE username=?',(body.username,)).fetchone()
    if row is None or not password_ok(body.password,row['password']): raise HTTPException(401,'用户名或密码错误')
    return {'token':token_for(row['id']),'user':{'id':row['id'],'username':row['username']}}


@app.get('/api/me')
def me(u=Depends(user)): return u


class CatInput(BaseModel):
    name: str=Field(min_length=1,max_length=40)
    birthday: date | None=None
    sex: Literal['male','female','unknown']='unknown'
    neutered: bool=False
    weight_kg: float | None=Field(default=None,gt=0,le=30)
    notes: str=Field(default='',max_length=2000)
    @field_validator('birthday')
    @classmethod
    def valid_birth(cls,v):
        if v and (v>health.today() or v<date(1990,1,1)): raise ValueError('出生日期不合理')
        return v


def cat_json(row):
    x=dict(row)
    with connect() as c:
        x['photo_count']=c.execute('SELECT COUNT(*) FROM photos WHERE cat_id=?',(x['id'],)).fetchone()[0]
        x['photos']=[r['id'] for r in c.execute('SELECT id FROM photos WHERE cat_id=? ORDER BY created_at',(x['id'],))]
    x['neutered']=bool(x['neutered']); x['active']=bool(x['active']); x['demo']=bool(x['demo'])
    return x


@app.get('/api/cats')
def cats(u=Depends(user)):
    with connect() as c: rows=c.execute('SELECT * FROM cats WHERE owner=? AND active=1 ORDER BY number',(u['id'],)).fetchall()
    return [cat_json(r) for r in rows]


@app.post('/api/cats',status_code=201)
def create_cat(b: CatInput,u=Depends(user)):
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        n=c.execute('SELECT COALESCE(MAX(number),0)+1 FROM cats WHERE owner=?',(u['id'],)).fetchone()[0]
        cur=c.execute('INSERT INTO cats(owner,number,name,birthday,sex,neutered,weight_kg,notes) VALUES(?,?,?,?,?,?,?,?)',
          (u['id'],n,b.name,b.birthday.isoformat() if b.birthday else None,b.sex,int(b.neutered),b.weight_kg,b.notes))
        cid=cur.lastrowid
    return cat_json(owned_cat(cid,u['id']))


@app.put('/api/cats/{cid}')
def update_cat(cid:int,b:CatInput,u=Depends(user)):
    owned_cat(cid,u['id'])
    with connect() as c: c.execute('UPDATE cats SET name=?,birthday=?,sex=?,neutered=?,weight_kg=?,notes=? WHERE id=?',
       (b.name,b.birthday.isoformat() if b.birthday else None,b.sex,int(b.neutered),b.weight_kg,b.notes,cid))
    return cat_json(owned_cat(cid,u['id']))


@app.delete('/api/cats/{cid}')
def archive_cat(cid:int,u=Depends(user)):
    owned_cat(cid,u['id'])
    with connect() as c: c.execute('UPDATE cats SET active=0 WHERE id=?',(cid,))
    return {'ok':True,'message':'档案已归档，历史监测记录保留'}


async def image_bytes(file):
    raw=await file.read(5*1024*1024+1)
    if len(raw)>5*1024*1024: raise HTTPException(413,'图片不能超过 5 MB')
    return raw


@app.get('/api/vision/status')
def vision_status(u=Depends(user)): return vision.status()


@app.post('/api/cats/{cid}/photos',status_code=201)
async def upload_photo(cid:int,file:UploadFile=File(...),u=Depends(user)):
    owned_cat(cid,u['id']); rate_limit(('photo',u['id']),20,60)
    with connect() as c:
        if c.execute('SELECT COUNT(*) FROM photos WHERE cat_id=?',(cid,)).fetchone()[0]>=50: raise HTTPException(400,'每只猫最多 50 张参考照片')
    raw=await image_bytes(file)
    try: im,embedding=await run_in_threadpool(vision.enrollment,raw)
    except ValueError as e: raise HTTPException(422,str(e))
    except RuntimeError as e: raise HTTPException(503,str(e))
    pid=uuid.uuid4().hex; folder=DATA/'photos'; folder.mkdir(exist_ok=True)
    path=folder/(pid+'.jpg'); im.save(path,format='JPEG',quality=90)
    with connect() as c: c.execute('INSERT INTO photos VALUES(?,?,?,?,?)',(pid,cid,str(path),json.dumps(embedding),now()))
    return {'id':pid,'cat_id':cid}


@app.get('/api/photos/{pid}')
def get_photo(pid:str,u=Depends(user)):
    with connect() as c: p=c.execute('SELECT p.path FROM photos p JOIN cats c ON p.cat_id=c.id WHERE p.id=? AND c.owner=?',(pid,u['id'])).fetchone()
    if p is None: raise HTTPException(404,'照片不存在')
    return Response(open(p['path'],'rb').read(),media_type='image/jpeg',headers={'Cache-Control':'private, max-age=300'})


@app.delete('/api/photos/{pid}')
def delete_photo(pid:str,u=Depends(user)):
    with connect() as c:
        p=c.execute('SELECT p.path FROM photos p JOIN cats c ON p.cat_id=c.id WHERE p.id=? AND c.owner=?',(pid,u['id'])).fetchone()
        if p is None: raise HTTPException(404,'照片不存在')
        c.execute('DELETE FROM photos WHERE id=?',(pid,))
    from pathlib import Path
    Path(p['path']).unlink(missing_ok=True)
    return {'ok':True}


class DeviceInput(BaseModel):
    name:str=Field(min_length=1,max_length=60)


def public_device(d):
    d=dict(d); d.pop('token_hash',None)
    seen=datetime.fromisoformat(d['last_seen']) if d['last_seen'] else None
    d['online']=bool(seen and (datetime.now(timezone.utc)-seen).total_seconds()<90)
    d['rtc_online']=d['id'] in robots
    d['status']=json.loads(d['status'])
    return d


@app.get('/api/devices')
def devices(u=Depends(user)):
    with connect() as c: rows=c.execute('SELECT * FROM devices WHERE owner=? ORDER BY name',(u['id'],)).fetchall()
    return [public_device(r) for r in rows]


@app.post('/api/devices',status_code=201)
def create_device(b:DeviceInput,u=Depends(user)):
    did=uuid.uuid4().hex; token=secrets.token_urlsafe(32)
    with connect() as c: c.execute('INSERT INTO devices(id,owner,name,token_hash) VALUES(?,?,?,?)',
        (did,u['id'],b.name,hashlib.sha256(token.encode()).hexdigest()))
    return {'device':public_device(owned_device(did,u['id'])),'device_token':token}


@app.post('/api/devices/{did}/rotate-token')
async def rotate_token(did:str,u=Depends(user)):
    owned_device(did,u['id']); token=secrets.token_urlsafe(32)
    with connect() as c: c.execute('UPDATE devices SET token_hash=? WHERE id=?',(hashlib.sha256(token.encode()).hexdigest(),did))
    if did in robots: await robots[did].close(code=1008)
    return {'device_token':token}


class Heartbeat(BaseModel):
    mode:Literal['mock','real']
    firmware:str=Field(default='1.0',max_length=40)
    cat_present:bool | None=None
    litter_level:int | None=Field(default=None,ge=0,le=100)


@app.post('/api/robot/heartbeat')
async def heartbeat(b:Heartbeat,d=Depends(device)):
    rate_limit(('hb',d['id']),10,60)
    with connect() as c: c.execute('UPDATE devices SET last_seen=?,status=? WHERE id=?',(now(),b.model_dump_json(),d['id']))
    await publish(d['id'],{'type':'status','device':public_device(owned_device(d['id'],d['owner']))})
    with connect() as c: cats=c.execute('SELECT id,number,name FROM cats WHERE owner=? AND active=1 ORDER BY number',(d['owner'],)).fetchall()
    return {'ok':True,'time':now(),'cats':[dict(r) for r in cats]}


class Event(BaseModel):
    event_id:str=Field(min_length=8,max_length=100,pattern=r'^[A-Za-z0-9_.:-]+$')
    cat_id:int | None=Field(default=None,gt=0)
    kind:Literal['elimination','scoop']
    started_at:datetime
    ended_at:datetime
    clump_g:float | None=Field(default=None,ge=0,le=5000)
    source:Literal['mock','real']='real'
    confidence:float | None=Field(default=None,ge=0,le=1)
    quality:Literal['valid','uncertain','sensor_error']='valid'
    @model_validator(mode='after')
    def check_times(self):
        if self.started_at.tzinfo is None or self.ended_at.tzinfo is None: raise ValueError('时间必须包含时区')
        seconds=(self.ended_at-self.started_at).total_seconds()
        if seconds<0 or seconds>86400: raise ValueError('起止时间或停留时长不合理')
        if self.ended_at>datetime.now(timezone.utc)+timedelta(minutes=5): raise ValueError('不能上报未来记录')
        if self.kind=='scoop' and self.cat_id is not None: raise ValueError('铲砂次数归属于设备，不归属于单只猫')
        return self


def ingest(e,d):
    if e.cat_id is not None:
        cat=owned_cat(e.cat_id,d['owner'])
        if not cat['active']: raise HTTPException(422,'猫咪档案已归档')
    quality='uncertain' if e.kind=='elimination' and (e.cat_id is None or (e.confidence is not None and e.confidence<vision.threshold)) else e.quality
    values=(e.event_id,d['id'],e.cat_id,e.kind,e.started_at.astimezone(timezone.utc).isoformat(),e.ended_at.astimezone(timezone.utc).isoformat(),
       health.day_of(e.started_at.isoformat()),(e.ended_at-e.started_at).total_seconds() if e.kind=='elimination' else None,
       e.clump_g,e.source,e.confidence,quality)
    with connect() as c:
        old=c.execute('SELECT * FROM events WHERE id=?',(e.event_id,)).fetchone()
        if old:
            if tuple(old)!=values: raise HTTPException(409,'event_id 已用于不同记录')
            return {'ok':True,'duplicate':True}
        c.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',values)
    return {'ok':True,'duplicate':False}


@app.post('/api/robot/events')
async def add_event(b:Event,d=Depends(device)):
    rate_limit(('event',d['id']),600,60)
    result=ingest(b,d)
    await publish(d['id'],{'type':'telemetry','event_id':b.event_id,'cat_id':b.cat_id})
    return result


class Coverage(BaseModel):
    day:date
    observed_seconds:int=Field(ge=0,le=86400)
    max_gap_s:int=Field(ge=0,le=86400)
    source:Literal['mock','real']='real'
    @field_validator('day')
    @classmethod
    def past_day(cls,v):
        if v>=health.today(): raise ValueError('仅可提交已结束日期的监测完整性')
        return v


@app.post('/api/robot/coverage')
def coverage(b:Coverage,d=Depends(device)):
    with connect() as c: c.execute('INSERT INTO coverage VALUES(?,?,?,?,?) ON CONFLICT(device_id,day,source) DO UPDATE SET seconds=excluded.seconds,max_gap_s=excluded.max_gap_s',
          (d['id'],b.day.isoformat(),b.observed_seconds,b.max_gap_s,b.source))
    return {'ok':True}


@app.post('/api/robot/frame')
async def frame(file:UploadFile=File(...),d=Depends(device)):
    did=d['id']; rate_limit(('frame',did),65,60)
    if did in frame_busy: raise HTTPException(429,'上一帧仍在处理')
    frame_busy.add(did)
    try:
        raw=await image_bytes(file)
        try: jpg,found=await run_in_threadpool(vision.recognize,raw,did,d['owner'])
        except ValueError as e: raise HTTPException(422,str(e))
        except RuntimeError as e: raise HTTPException(503,str(e))
        frames[did]={'jpeg':jpg,'faces':found,'time':now(),'at':time.monotonic()}
        await publish(did,{'type':'recognition','faces':found,'time':frames[did]['time']})
        return {'faces':found,'time':frames[did]['time']}
    finally: frame_busy.discard(did)


@app.get('/api/devices/{did}/snapshot')
def snapshot(did:str,u=Depends(user)):
    owned_device(did,u['id']); f=frames.get(did)
    if not f or time.monotonic()-f['at']>90: raise HTTPException(404,'暂无摄像头画面，设备可能离线')
    return Response(f['jpeg'],media_type='image/jpeg',headers={'Cache-Control':'no-store'})


@app.get('/api/devices/{did}/recognition')
def recognition(did:str,u=Depends(user)):
    owned_device(did,u['id']); f=frames.get(did)
    return {'faces':f['faces'] if f else [],'time':f['time'] if f else None,'stale':not f or time.monotonic()-f['at']>10}


@app.get('/api/cats/{cid}/health')
def cat_health(cid:int,days:int=Query(30,ge=7,le=90),source:Literal['mock','real']='real',u=Depends(user)):
    owned_cat(cid,u['id']); start=(health.today()-timedelta(days=117)).isoformat()
    with connect() as c:
        es=[dict(r) for r in c.execute('SELECT e.* FROM events e JOIN devices d ON d.id=e.device_id WHERE d.owner=? AND e.cat_id=? AND e.day>=?',(u['id'],cid,start))]
        device_ids=[r['id'] for r in c.execute('SELECT id FROM devices WHERE owner=?',(u['id'],))]
        cov=[dict(r) for r in c.execute('SELECT v.* FROM coverage v JOIN devices d ON d.id=v.device_id WHERE d.owner=? AND v.day>=?',(u['id'],start))]
        ambiguous={r['day'] for r in c.execute("SELECT e.day FROM events e JOIN devices d ON e.device_id=d.id WHERE d.owner=? AND e.source=? AND e.kind='elimination' AND (e.cat_id IS NULL OR e.quality!='valid') AND e.day>=?",(u['id'],source,start))}
    # 缺少任一设备完整性或存在未归属访问，则不可把少次数解释为个体异常。
    existing={(x['device_id'],x['day'],x['source']) for x in cov}
    for i in range(days+28):
        day=(health.today()-timedelta(days=i)).isoformat()
        for did in device_ids:
            if (did,day,source) not in existing or day in ambiguous:
                cov.append({'day':day,'device_id':did,'source':source,'seconds':0,'max_gap_s':86400})
    result=health.report(es,cov,days=days+28,source=source)
    result['days']=result['days'][-days:]
    result['alerts']=[a for a in result['alerts'] if a['day']>=result['days'][0]['day']]
    with connect() as c:
        for row in result['days']:
            c.execute('INSERT INTO assessments VALUES(?,?,?,?,?) ON CONFLICT(cat_id,day,source) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at',(cid,row['day'],source,json.dumps(row,ensure_ascii=False),now()))
        ack={r['alert_key'] for r in c.execute('SELECT alert_key FROM acknowledgements WHERE owner=?',(u['id'],))}
    for a in result['alerts']:
        a['key']=str(cid)+':'+a['key']; a['acknowledged']=a['key'] in ack
    result['cat_id']=cid
    return result


@app.get('/api/cats/{cid}/events')
def cat_events(cid:int,source:Literal['mock','real']='real',u=Depends(user)):
    owned_cat(cid,u['id'])
    with connect() as c: rows=c.execute('SELECT * FROM events WHERE cat_id=? AND source=? ORDER BY started_at DESC LIMIT 100',(cid,source)).fetchall()
    return [dict(r) for r in rows]


class Ack(BaseModel):
    key:str=Field(min_length=3,max_length=160)


@app.post('/api/alerts/acknowledge')
def acknowledge(b:Ack,u=Depends(user)):
    try: cid=int(b.key.split(':')[0])
    except ValueError: raise HTTPException(422,'预警编号无效')
    owned_cat(cid,u['id'])
    with connect() as c: c.execute('INSERT OR IGNORE INTO acknowledgements VALUES(?,?,?)',(u['id'],b.key,now()))
    return {'ok':True}


@app.get('/api/devices/{did}/summary')
def summary(did:str,source:Literal['mock','real']='real',u=Depends(user)):
    owned_device(did,u['id'])
    with connect() as c:
        scoops=c.execute("SELECT COUNT(*) FROM events WHERE device_id=? AND source=? AND day=? AND kind='scoop'",(did,source,health.today().isoformat())).fetchone()[0]
        unknown=c.execute("SELECT COUNT(*) FROM events WHERE device_id=? AND source=? AND day=? AND kind='elimination' AND (cat_id IS NULL OR quality!='valid')",(did,source,health.today().isoformat())).fetchone()[0]
        cmds=[dict(r) for r in c.execute('SELECT * FROM commands WHERE device_id=? ORDER BY created_at DESC LIMIT 10',(did,))]
    return {'scoops_today':scoops,'unknown_visits_today':unknown,'commands':cmds,'source':source}


class CommandInput(BaseModel):
    action:Literal['scoop','stop']


@app.post('/api/devices/{did}/commands',status_code=202)
async def send_command(did:str,b:CommandInput,u=Depends(user)):
    d=owned_device(did,u['id']);rate_limit(('cmd',did),10,60)
    if not public_device(d)['online']: raise HTTPException(409,'设备离线，无法发送指令')
    cid=uuid.uuid4().hex
    with connect() as c: c.execute('INSERT INTO commands(id,device_id,action,status,created_at,expires_at) VALUES(?,?,?,?,?,?)',
      (cid,did,b.action,'pending',now(),(datetime.now(timezone.utc)+timedelta(seconds=60)).isoformat()))
    await publish(did,{'type':'command','id':cid,'status':'pending'})
    return {'id':cid,'status':'pending'}


@app.get('/api/robot/commands')
def robot_commands(d=Depends(device)):
    with connect() as c:
        c.execute("UPDATE commands SET status='expired' WHERE device_id=? AND status='pending' AND expires_at<?",(d['id'],now()))
        rows=c.execute("SELECT * FROM commands WHERE device_id=? AND status='pending' ORDER BY created_at",(d['id'],)).fetchall()
    return [dict(r) for r in rows]


class CommandResult(BaseModel):
    status:Literal['completed','rejected','failed']
    result:str=Field(default='',max_length=500)


@app.post('/api/robot/commands/{cmd_id}/result')
async def command_result(cmd_id:str,b:CommandResult,d=Depends(device)):
    with connect() as c:
        row=c.execute('SELECT * FROM commands WHERE id=? AND device_id=?',(cmd_id,d['id'])).fetchone()
        if not row: raise HTTPException(404,'指令不存在')
        if row['expires_at']<now() or row['status']=='expired': raise HTTPException(409,'指令已过期')
        if row['status']!='pending':
            if row['status']==b.status and row['result']==b.result: return {'ok':True,'duplicate':True}
            raise HTTPException(409,'指令已处理')
        c.execute('UPDATE commands SET status=?,result=? WHERE id=?',(b.status,b.result,cmd_id))
    await publish(d['id'],{'type':'command','id':cmd_id,'status':b.status})
    return {'ok':True}


def ice_servers(uid):
    host=os.getenv('TURN_HOST','cat.yhsun.cn'); secret=os.getenv('TURN_SECRET','')
    if not secret: return []
    username=f'{int(time.time())+3600}:{uid}'
    credential=base64.b64encode(hmac.new(secret.encode(),username.encode(),hashlib.sha1).digest()).decode()
    return [{'urls':[f'stun:{host}:3478']}, {'urls':[f'turn:{host}:3478?transport=udp',f'turn:{host}:3478?transport=tcp'],
      'username':username,'credential':credential}]


@app.get('/api/rtc/config')
def rtc_config(u=Depends(user)): return {'iceServers':ice_servers(u['id']),'turn_configured':bool(os.getenv('TURN_SECRET'))}


class Offer(BaseModel):
    sdp:str=Field(min_length=10,max_length=100000)
    type:Literal['offer']='offer'
    mode:Literal['monitor','call']='call'


@app.post('/api/devices/{did}/rtc/offer')
async def rtc_offer(did:str,b:Offer,u=Depends(user)):
    owned_device(did,u['id']); rate_limit(('rtc',did),10,60)
    if did not in robots: raise HTTPException(409,'机器人通话端未连接，请先启动模拟端或真机代理')
    current=calls.get(did)
    if current and time.monotonic()-current['at']<45: raise HTTPException(409,'设备正在通话，请先挂断')
    session_id=uuid.uuid4().hex; future=asyncio.get_running_loop().create_future()
    pending[session_id]=future; calls[did]={'id':session_id,'owner':u['id'],'at':time.monotonic()}
    try:
        await asyncio.wait_for(robots[did].send_json({'type':'offer','session_id':session_id,**b.model_dump(),'iceServers':ice_servers(u['id'])}),5)
        answer=await asyncio.wait_for(future,30)
        if answer.get('error'):
            calls.pop(did,None)
            raise HTTPException(502,answer['error'])
        return {'type':'answer','sdp':answer['sdp'],'session_id':session_id}
    except (asyncio.TimeoutError,WebSocketDisconnect,RuntimeError):
        calls.pop(did,None)
        raise HTTPException(504,'视频连接超时，请检查机器人和 TURN 配置')
    finally: pending.pop(session_id,None)


class Session(BaseModel):
    session_id:str=Field(min_length=8,max_length=80)


@app.post('/api/devices/{did}/rtc/keepalive')
def call_keepalive(did:str,b:Session,u=Depends(user)):
    owned_device(did,u['id']); current=calls.get(did)
    if not current or current['id']!=b.session_id or current['owner']!=u['id']: raise HTTPException(404,'通话已结束')
    current['at']=time.monotonic()
    return {'ok':True}


@app.post('/api/devices/{did}/rtc/hangup')
async def hangup(did:str,b:Session,u=Depends(user)):
    owned_device(did,u['id']); current=calls.get(did)
    if current and current['id']==b.session_id and current['owner']==u['id']:
        calls.pop(did,None)
        if did in robots: await robots[did].send_json({'type':'hangup','session_id':b.session_id})
    return {'ok':True}


@app.websocket('/api/ws/device/{did}')
async def watch(ws:WebSocket,did:str):
    await ws.accept()
    try:
        auth=await asyncio.wait_for(ws.receive_json(),10)
        u=user_from_token(auth.get('token','')); owned_device(did,u['id'])
        if len(watchers[did])>=4: raise HTTPException(429,'连接数量过多')
        watchers[did].add(ws)
        await ws.send_json({'type':'ready'})
        while True:
            msg=await asyncio.wait_for(ws.receive_json(),90)
            if msg.get('type')=='ping': await ws.send_json({'type':'pong'})
    except (HTTPException,WebSocketDisconnect,asyncio.TimeoutError,ValueError): pass
    finally:
        watchers[did].discard(ws)
        try: await ws.close()
        except RuntimeError: pass


@app.websocket('/api/ws/robot')
async def robot_socket(ws:WebSocket):
    await ws.accept(); did=None
    try:
        auth=await asyncio.wait_for(ws.receive_json(),10)
        d=device('Bearer '+auth.get('token',''));did=d['id']
        if did in robots: await robots[did].close(code=1000)
        robots[did]=ws; await ws.send_json({'type':'ready','device_id':did})
        while True:
            msg=await asyncio.wait_for(ws.receive_json(),90)
            if msg.get('type')=='ping': await ws.send_json({'type':'pong'})
            elif msg.get('type')=='answer':
                sid=msg.get('session_id'); call=calls.get(did)
                if call and call['id']==sid and sid in pending and not pending[sid].done():
                    if len(msg.get('sdp',''))<=100000: pending[sid].set_result(msg)
    except (HTTPException,WebSocketDisconnect,asyncio.TimeoutError,ValueError): pass
    finally:
        if robots.get(did) is ws:
            robots.pop(did,None);calls.pop(did,None)
        try: await ws.close()
        except RuntimeError: pass


@app.post('/api/devices/{did}/mock/seed')
async def mock_seed(did:str,u=Depends(user)):
    if os.getenv('ALLOW_MOCK','true').lower()!='true': raise HTTPException(403,'服务器已关闭模拟数据功能')
    d=owned_device(did,u['id']);rate_limit(('seed',did),2,60)
    from .mock_data import seed
    result=await run_in_threadpool(seed,d)
    await publish(did,{'type':'telemetry','mock':True})
    return result
