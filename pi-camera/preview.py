#!/usr/bin/env python3
import json
import logging
import os
from pathlib import Path
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import cv2
import numpy as np
from detector import Detector

ROOT = Path(__file__).resolve().parent
INTERVAL = 1 / max(1, min(15, float(os.getenv('DETECT_FPS', '5'))))
condition = threading.Condition()
frame = None
sequence = 0
updated = 0
state = {'ok':False,'cats':[],'count':0,'total_ids':0,'fps':0,'error':'正在初始化模型','model':'MobileNet-SSD','inference':'raspberry-pi'}

def worker():
    global frame,sequence,updated,state
    detector = Detector()
    logging.info('Local model loaded; inference running on Raspberry Pi')
    while True:
        started = time.monotonic()
        try:
            with urllib.request.urlopen('http://127.0.0.1:8080/snapshot.jpg',timeout=5) as response:
                jpeg = response.read()
            image = cv2.imdecode(np.frombuffer(jpeg,dtype=np.uint8),cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError('摄像头图像解码失败')
            cats = detector.update(detector.detect(image))
            image = detector.annotate(image,cats)
            success,encoded = cv2.imencode('.jpg',image,[cv2.IMWRITE_JPEG_QUALITY,82])
            if not success:
                raise ValueError('画面编码失败')
            elapsed = time.monotonic()-started
            with condition:
                frame = encoded.tobytes()
                updated = time.monotonic()
                sequence += 1
                state = {'ok':True,'cats':[{k:t[k] for k in ['id','bbox','confidence']} for t in cats],
                         'count':len(cats),'total_ids':detector.next_id-1,'fps':round(1/max(INTERVAL,elapsed),1),
                         'error':None,'model':'MobileNet-SSD','inference':'raspberry-pi','width':image.shape[1],'height':image.shape[0]}
                condition.notify_all()
            time.sleep(max(0,INTERVAL-(time.monotonic()-started)))
        except Exception as error:
            logging.exception('Camera/detection failure')
            with condition:
                state = dict(state,ok=False,error=str(error))
                condition.notify_all()
            time.sleep(2)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split('?',1)[0]
        if path == '/':
            self.reply('text/html; charset=utf-8',(ROOT/'index.html').read_bytes())
        elif path in ['/health','/api/status']:
            with condition:
                payload = dict(state,frames=sequence)
                payload['ok'] = bool(state['ok'] and time.monotonic()-updated < 5)
            self.reply('application/json; charset=utf-8',json.dumps(payload,ensure_ascii=False).encode(),200 if path != '/health' or payload['ok'] else 503)
        elif path == '/snapshot.jpg':
            with condition:
                jpeg = frame if state['ok'] and time.monotonic()-updated < 5 else None
            self.reply('image/jpeg',jpeg) if jpeg else self.send_error(503)
        elif path == '/stream.mjpg':
            self.send_response(200)
            self.send_header('Content-Type','multipart/x-mixed-replace; boundary=frame')
            self.send_header('Cache-Control','no-store')
            self.end_headers()
            previous = -1
            try:
                while True:
                    with condition:
                        ready = condition.wait_for(lambda: sequence != previous and frame is not None and state['ok'],timeout=10)
                        if not ready:
                            return
                        jpeg,previous = frame,sequence
                    self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: '+str(len(jpeg)).encode()+b'\r\n\r\n'+jpeg+b'\r\n')
                    self.wfile.flush()
            except (BrokenPipeError,ConnectionResetError,TimeoutError):
                pass
        else:
            self.send_error(404)

    def reply(self,kind,payload,status=200):
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(payload)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(payload)

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    threading.Thread(target=worker,daemon=True).start()
    server = ThreadingHTTPServer(('0.0.0.0',8081),Handler)
    server.daemon_threads = True
    server.serve_forever()
