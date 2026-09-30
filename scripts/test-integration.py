"""真实 HTTP/WS/WebRTC 联通测试：启动独立后端和模拟端，验证双向媒体。"""
import asyncio
import importlib.util
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from aiortc import RTCPeerConnection, RTCSessionDescription, RTCConfiguration

ROOT=Path(__file__).resolve().parents[1]
API='http://127.0.0.1:18765'


async def check():
    env=dict(os.environ,DATA_DIR=tempfile.mkdtemp(prefix='cat-integration-'),JWT_SECRET=secrets.token_urlsafe(48),FACE_MODEL=str(ROOT/'models/dinov2-small-int8.onnx'))
    log=open('/tmp/cat-integration-api.log','w')
    backend=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--port','18765','--host','127.0.0.1'],cwd=ROOT/'backend',env=env,stdout=log,stderr=log)
    robot=None;pc=None;robot_log=None
    try:
        async with httpx.AsyncClient(base_url=API,trust_env=False,timeout=40) as client:
            for _ in range(100):
                try:
                    if (await client.get('/api/healthz')).is_success:break
                except httpx.HTTPError:pass
                await asyncio.sleep(.1)
            else:raise RuntimeError('后端启动失败')
            response=await client.post('/api/auth/register',json={'username':'integration'+secrets.token_hex(4),'password':secrets.token_urlsafe(16)});response.raise_for_status()
            client.headers['Authorization']='Bearer '+response.json()['token']
            response=await client.post('/api/devices',json={'name':'integration mock'});response.raise_for_status();d=response.json();did=d['device']['id']
            response=await client.post(f'/api/devices/{did}/mock/seed');response.raise_for_status()
            robot_env=dict(os.environ,API_BASE=API,DEVICE_TOKEN=d['device_token'],ROBOT_MODE='mock',ROBOT_DATA_DIR=tempfile.mkdtemp(prefix='cat-robot-test-'),MOCK_EVENT_SECONDS='10')
            robot_log=open('/tmp/cat-integration-robot.log','w')
            robot=subprocess.Popen([sys.executable,'robot.py'],cwd=ROOT/'robot-mock',env=robot_env,stdout=robot_log,stderr=robot_log)
            for _ in range(100):
                devices=(await client.get('/api/devices')).json()
                if devices[0]['online'] and devices[0]['rtc_online']:break
                await asyncio.sleep(.1)
            else:raise RuntimeError('模拟端连接失败')
            await asyncio.sleep(2)
            snapshot=await client.get(f'/api/devices/{did}/snapshot');assert snapshot.is_success and snapshot.headers['content-type']=='image/jpeg'
            spec=importlib.util.spec_from_file_location('test_robot',ROOT/'robot-mock/robot.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            pc=RTCPeerConnection(RTCConfiguration(iceServers=[]))
            pc.addTrack(module.MockVideo());pc.addTrack(module.MockAudio())
            received={'video':0,'audio':0};tasks=[]
            @pc.on('track')
            def on_track(track):
                async def consume():
                    try:
                        while True:await track.recv();received[track.kind]+=1
                    except Exception:pass
                tasks.append(asyncio.create_task(consume()))
            offer=await pc.createOffer();await pc.setLocalDescription(offer)
            response=await client.post(f'/api/devices/{did}/rtc/offer',json={'type':'offer','sdp':pc.localDescription.sdp,'mode':'call'});response.raise_for_status();answer=response.json()
            await pc.setRemoteDescription(RTCSessionDescription(sdp=answer['sdp'],type='answer'))
            for _ in range(100):
                if received['audio']>=10 and received['video']>=10:break
                await asyncio.sleep(.1)
            assert received['audio']>=10 and received['video']>=10,received
            stats=await pc.getStats()
            outgoing=[s for s in stats.values() if s.type=='outbound-rtp']
            assert all(s.packetsSent>0 for s in outgoing) and len(outgoing)>=2
            response=await client.post(f'/api/devices/{did}/rtc/hangup',json={'session_id':answer['session_id']});response.raise_for_status()
            await pc.close();pc=None
            for t in tasks:t.cancel()
            response=await client.post(f'/api/devices/{did}/commands',json={'action':'scoop'});response.raise_for_status();cmd=response.json()['id']
            for _ in range(120):
                summary=(await client.get(f'/api/devices/{did}/summary?source=mock')).json()
                if any(x['id']==cmd and x['status']=='completed' for x in summary['commands']):break
                await asyncio.sleep(.1)
            else:raise RuntimeError('模拟铲砂指令未完成')
            # 检查媒体统计（由机器人在挂断前写入日志），确认其实际消费了手机媒体。
            robot_log.flush()
            robot_text=Path('/tmp/cat-integration-robot.log').read_text()
            assert '收到手机媒体' in robot_text,robot_text
            cats=(await client.get('/api/cats')).json()
            health=(await client.get(f"/api/cats/{cats[0]['id']}/health?source=mock")).json()
            assert health['baseline_ready'] and health['alerts']
            result={'http_auth':'passed','snapshot':'passed','robot_websocket':'passed','received_frames':received,
                'outbound_packets':{x.kind:x.packetsSent for x in outgoing},'scoop_command':'completed','health_alerts':len(health['alerts'])}
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return result
    finally:
        if pc:await pc.close()
        for process in [robot,backend]:
            if process:process.terminate()
        for process in [robot,backend]:
            if process:
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:process.kill()
        log.close()
        if robot_log:robot_log.close()


if __name__=='__main__':asyncio.run(check())
