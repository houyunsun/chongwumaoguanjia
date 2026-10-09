"""同一协议的模拟/真机代理。真实传感器通过本地 JSONL 队列接入。"""
import asyncio
import io
import json
import logging
import math
import os
import random
import sqlite3
import time
import uuid
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

import av
import httpx
import numpy as np
from PIL import Image, ImageDraw
import websockets
from aiortc import RTCPeerConnection, RTCSessionDescription, RTCConfiguration, RTCIceServer, VideoStreamTrack, AudioStreamTrack
from aiortc.contrib.media import MediaPlayer, MediaRecorder, MediaRelay, MediaBlackhole

logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
log=logging.getLogger('robot')
BASE=os.getenv('API_BASE','https://cat.yhsun.cn').rstrip('/')
TOKEN=os.getenv('DEVICE_TOKEN','')
MODE=os.getenv('ROBOT_MODE','mock')
STORE=Path(os.getenv('ROBOT_DATA_DIR','./robot-data')); STORE.mkdir(parents=True,exist_ok=True)
if MODE not in ('mock','real'): raise RuntimeError('ROBOT_MODE 只能是 mock 或 real')
# PyAV wheels bundle ALSA with a build-time config prefix; use the host config.
if Path('/usr/share/alsa/alsa.conf').exists():
    os.environ.setdefault('ALSA_CONFIG_PATH','/usr/share/alsa/alsa.conf')
    os.environ.setdefault('ALSA_CONFIG_DIR','/usr/share/alsa')


def mock_image(t=None):
    t=t if t is not None else time.time()
    im=Image.new('RGB',(640,480),'#e8eee9');d=ImageDraw.Draw(im)
    d.rectangle((0,0,640,52),fill='#1b4839')
    d.text((20,18),'MOCK CAMERA / CAT ROBOT',fill='white')
    d.rectangle((70,300,570,425),fill='#bacbbb',outline='#687a6c',width=4)
    x=int(300+70*math.sin(t/2))
    d.ellipse((x-65,160,x+65,290),fill='#b99572')
    d.polygon([(x-58,183),(x-65,118),(x-18,155)],fill='#b99572')
    d.polygon([(x+58,183),(x+65,118),(x+18,155)],fill='#b99572')
    d.ellipse((x-37,195,x-25,208),fill='#25362c');d.ellipse((x+25,195,x+37,208),fill='#25362c')
    d.polygon([(x-7,219),(x+7,219),(x,227)],fill='#664c42')
    d.text((20,444),datetime.now().strftime('%Y-%m-%d %H:%M:%S')+' | simulated image, no identity claim',fill='#33483c')
    return im


class MockVideo(VideoStreamTrack):
    def __init__(self):
        super().__init__(); self.index=0; self.started=None
    async def recv(self):
        if self.started is None:self.started=time.monotonic()
        delay=self.started+self.index/15-time.monotonic()
        if delay>0:await asyncio.sleep(delay)
        frame=av.VideoFrame.from_image(mock_image());frame.pts=self.index*6000;frame.time_base=Fraction(1,90000)
        self.index+=1
        return frame


class MockAudio(AudioStreamTrack):
    def __init__(self):
        super().__init__(); self.samples=0; self.started=None
    async def recv(self):
        if self.started is None:self.started=time.monotonic()
        delay=self.started+self.samples/48000-time.monotonic()
        if delay>0:await asyncio.sleep(delay)
        a=(1200*np.sin(2*np.pi*440*(np.arange(960)+self.samples)/48000)).astype(np.int16)
        frame=av.AudioFrame.from_ndarray(a[None],format='s16',layout='mono')
        frame.sample_rate=48000;frame.pts=self.samples;frame.time_base=Fraction(1,48000);self.samples+=960
        return frame


class ScaledVideo(VideoStreamTrack):
    def __init__(self, source):
        super().__init__()
        self.source=source
    async def recv(self):
        frame=await self.source.recv()
        scaled=frame.reformat(width=640,height=max(2,round(frame.height*640/frame.width/2)*2))
        scaled.pts=frame.pts;scaled.time_base=frame.time_base
        return scaled
    def stop(self):
        self.source.stop()
        super().stop()


class Robot:
    def __init__(self):
        self.http=httpx.AsyncClient(base_url=BASE,headers={'Authorization':'Bearer '+TOKEN},timeout=35,trust_env=False)
        self.cats=[];self.peers={};self.relay=MediaRelay();self.player=None
        self.latest=None;self.answered_commands=set()
        self.microphone=None
        self.db=sqlite3.connect(STORE/'outbox.sqlite3')
        self.db.execute('CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY,route TEXT,payload TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS offsets(path TEXT PRIMARY KEY,position INTEGER)');self.db.commit()

    def enqueue(self,route,payload):
        key=payload.get('event_id') or uuid.uuid4().hex
        self.db.execute('INSERT OR IGNORE INTO outbox VALUES(?,?,?)',(key,route,json.dumps(payload)));self.db.commit()

    async def flush(self):
        for key,route,payload in self.db.execute('SELECT * FROM outbox LIMIT 100').fetchall():
            try:
                r=await self.http.post(route,json=json.loads(payload))
                if r.is_success:
                    self.db.execute('DELETE FROM outbox WHERE id=?',(key,));self.db.commit()
                elif r.status_code in (400,403,404,409,422):
                    # 留存死信，避免无效消息永久阻挡其他记录。
                    with (STORE/'rejected.jsonl').open('a') as f:f.write(json.dumps({'id':key,'status':r.status_code,'payload':json.loads(payload),'reason':r.text})+'\n')
                    self.db.execute('DELETE FROM outbox WHERE id=?',(key,));self.db.commit()
            except httpx.HTTPError:return

    def sensor_queue(self):
        path=Path(os.getenv('SENSOR_QUEUE',str(STORE/'sensor.jsonl')))
        if not path.exists():return
        old=self.db.execute('SELECT position FROM offsets WHERE path=?',(str(path),)).fetchone()
        pos=old[0] if old else 0
        if path.stat().st_size<pos:pos=0
        with path.open('r') as f:
            f.seek(pos)
            while True:
                line=f.readline()
                if not line or not line.endswith('\n'):break
                try:
                    item=json.loads(line);route=item['route'];payload=item['payload']
                    if route not in ('/api/robot/events','/api/robot/coverage'):raise ValueError('route not allowed')
                    payload['source']='real';self.enqueue(route,payload)
                except (ValueError,KeyError) as e:log.error('传感器行无效：%s',e)
                self.db.execute('INSERT INTO offsets VALUES(?,?) ON CONFLICT(path) DO UPDATE SET position=excluded.position',(str(path),f.tell()));self.db.commit()

    async def real_camera(self):
        source=os.getenv('CAMERA_DEVICE','/dev/video0')
        fmt=os.getenv('CAMERA_FORMAT','v4l2')
        options={'video_size':'640x480','framerate':'15'} if fmt=='v4l2' else {}
        self.player=MediaPlayer(source,format=fmt,options=options,timeout=10 if source.startswith('http') else None)
        if not self.player.video:raise RuntimeError('摄像头未提供视频轨')
        # The live camera must drop old frames when inference or teardown stalls.
        track=self.relay.subscribe(self.player.video,buffered=False)
        while True:
            try:
                self.latest=(await track.recv()).to_image()
                self.latest.thumbnail((640,480))
            except Exception as e:
                self.latest=None
                raise RuntimeError('摄像头连接中断，需要重新连接') from e

    async def telemetry(self):
        next_event=time.monotonic()+10
        while True:
            try:
                r=await self.http.post('/api/robot/heartbeat',json={'mode':MODE,'firmware':'cat-butler-1.0','cat_present':None if MODE=='real' else False,'litter_level':None if MODE=='real' else 80})
                r.raise_for_status();self.cats=r.json()['cats']
                if MODE=='mock' and self.cats and time.monotonic()>=next_event:
                    t=datetime.now(timezone.utc)-timedelta(seconds=60)
                    self.enqueue('/api/robot/events',{'event_id':uuid.uuid4().hex,'cat_id':random.choice(self.cats)['id'],'kind':'elimination',
                       'started_at':t.isoformat(),'ended_at':(t+timedelta(seconds=random.randint(40,70))).isoformat(),'clump_g':random.randint(60,90),'source':'mock','confidence':1,'quality':'valid'})
                    next_event=time.monotonic()+int(os.getenv('MOCK_EVENT_SECONDS','120'))
                if MODE=='real':self.sensor_queue()
                await self.flush();await self.commands()
            except Exception as e:log.warning('数据连接失败，将重试：%s',type(e).__name__)
            await asyncio.sleep(10)

    async def snapshots(self):
        while True:
            im=mock_image() if MODE=='mock' else self.latest
            if im is not None:
                b=io.BytesIO();im.save(b,format='JPEG',quality=75)
                try:
                    r=await self.http.post('/api/robot/frame',files={'file':('camera.jpg',b.getvalue(),'image/jpeg')})
                    if r.is_success and MODE=='real':
                        # 传感器程序可读取稳定识别结果；未知 cat_id 必须仍为 null。
                        tmp=STORE/'recognition.tmp';tmp.write_text(json.dumps(r.json()));tmp.replace(STORE/'recognition.json')
                except httpx.HTTPError:pass
            await asyncio.sleep(float(os.getenv('FRAME_INTERVAL','2')))

    async def commands(self):
        r=await self.http.get('/api/robot/commands');r.raise_for_status()
        for cmd in r.json():
            if cmd['id'] in self.answered_commands:continue
            if MODE=='real':
                # 不臆造电机引脚与安全互锁；真实驱动接入前明确拒绝。
                status,result='rejected','真机电机驱动与猫在盆内安全互锁未配置，未执行动作'
            else:
                status,result='completed','模拟执行，不控制真实电机'
                if cmd['action']=='scoop':
                    t=datetime.now(timezone.utc).isoformat()
                    self.enqueue('/api/robot/events',{'event_id':'command-'+cmd['id'],'kind':'scoop','started_at':t,'ended_at':t,'source':'mock'})
            reply=await self.http.post('/api/robot/commands/'+cmd['id']+'/result',json={'status':status,'result':result})
            if reply.is_success:self.answered_commands.add(cmd['id'])

    async def close_peer(self,sid):
        item=self.peers.pop(sid,None)
        if item:
            log.info('收到手机媒体 audio=%s video=%s',item['received']['audio'],item['received']['video'])
            await item['pc'].close()
            for task in item['tasks']:task.cancel()
            for sink in item['sinks']:await sink.stop()
            for track in item['tracks']:track.stop()
            if not self.peers and self.microphone and self.microphone.audio:
                self.microphone.audio.stop()
                self.microphone=None

    async def consume(self,track,sid):
        try:
            while True:
                await track.recv()
                if sid in self.peers:self.peers[sid]['received'][track.kind]+=1
        except Exception:pass

    async def answer(self,msg):
        for sid in list(self.peers):await self.close_peer(sid)
        sid=msg['session_id']
        servers=[RTCIceServer(**x) for x in msg.get('iceServers',[])]
        pc=RTCPeerConnection(RTCConfiguration(iceServers=servers))
        item={'pc':pc,'tasks':[],'sinks':[],'tracks':[],'received':{'audio':0,'video':0},'created':time.monotonic()}
        self.peers[sid]=item
        @pc.on('track')
        def on_track(track):
            # 手机音频输出到树莓派扬声器；手机视频显示到配置的帧缓冲设备。
            output=os.getenv('AUDIO_OUTPUT') if track.kind=='audio' else os.getenv('VIDEO_OUTPUT')
            if MODE=='real' and output:
                sink=MediaRecorder(output,format='alsa' if track.kind=='audio' else 'fbdev')
                sink.addTrack(track);item['sinks'].append(sink);item['tasks'].append(asyncio.create_task(sink.start()))
            else:item['tasks'].append(asyncio.create_task(self.consume(track,sid)))
        @pc.on('connectionstatechange')
        async def changed():
            log.info('通话状态 %s',pc.connectionState)
            if pc.connectionState in ('failed','closed'):asyncio.create_task(self.close_peer(sid))
        await pc.setRemoteDescription(RTCSessionDescription(sdp=msg['sdp'],type='offer'))
        if MODE=='mock':
            video,audio=MockVideo(),MockAudio()
        else:
            if not self.player:raise RuntimeError('真机摄像头尚未初始化')
            video=ScaledVideo(self.relay.subscribe(self.player.video,buffered=False));audio=None
            if os.getenv('AUDIO_INPUT'):
                if self.microphone is None:
                    self.microphone=MediaPlayer(os.environ['AUDIO_INPUT'],format='alsa',options={'sample_rate':'48000','channels':'1'})
                if self.microphone.audio:audio=self.relay.subscribe(self.microphone.audio,buffered=False)
        pc.addTrack(video);item['tracks'].append(video)
        if audio:pc.addTrack(audio);item['tracks'].append(audio)
        answer=await pc.createAnswer();await pc.setLocalDescription(answer)
        return {'type':'answer','session_id':sid,'sdp':pc.localDescription.sdp}

    async def signalling(self):
        url=BASE.replace('https://','wss://').replace('http://','ws://')+'/api/ws/robot'
        while True:
            try:
                async with websockets.connect(url,max_size=150000,proxy=None) as ws:
                    await ws.send(json.dumps({'token':TOKEN}));await ws.recv()
                    async def ping():
                        while True:await asyncio.sleep(20);await ws.send(json.dumps({'type':'ping'}))
                    task=asyncio.create_task(ping())
                    try:
                        async for raw in ws:
                            msg=json.loads(raw)
                            if msg['type']=='offer':
                                try:reply=await asyncio.wait_for(self.answer(msg),25)
                                except Exception as e:
                                    log.exception('通话建立失败');await self.close_peer(msg['session_id'])
                                    reply={'type':'answer','session_id':msg['session_id'],'error':str(e)}
                                await ws.send(json.dumps(reply))
                            elif msg['type']=='hangup':await self.close_peer(msg['session_id'])
                    finally:task.cancel()
            except Exception as e:log.warning('通话信令断开，将重连：%s',type(e).__name__)
            for sid in list(self.peers):await self.close_peer(sid)
            if self.microphone and self.microphone.audio:
                self.microphone.audio.stop()
                self.microphone=None
            await asyncio.sleep(3)

    async def main(self):
        if not TOKEN:raise RuntimeError('请设置 DEVICE_TOKEN，在 App 设备页创建或重置后获取')
        coros=[self.telemetry(),self.snapshots(),self.signalling()]
        if MODE=='real':coros.append(self.real_camera())
        try:await asyncio.gather(*coros)
        finally:
            for sid in list(self.peers):await self.close_peer(sid)
            if self.player:
                if self.player.video:self.player.video.stop()
                if self.player.audio:self.player.audio.stop()
            await self.http.aclose();self.db.close()
            if self.microphone and self.microphone.audio:self.microphone.audio.stop()


if __name__=='__main__':asyncio.run(Robot().main())
