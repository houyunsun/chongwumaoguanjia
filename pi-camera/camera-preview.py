#!/usr/bin/env python3
import json
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

condition = threading.Condition()
frame = None
sequence = 0
last_frame = 0

PAGE = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>树莓派摄像头</title><style>body{margin:0;background:#111827;color:#e5e7eb;font:16px system-ui;text-align:center}main{max-width:1000px;margin:32px auto;padding:0 16px}h1{font-size:24px}img{width:100%;height:auto;background:#030712;border-radius:12px}p{color:#9ca3af}</style><main><h1>树莓派摄像头实时画面</h1><p id="status">正在连接 · 1280 × 720 · MJPEG</p><img id="camera" src="/stream.mjpg" alt="摄像头实时画面"><p>同一局域网内可访问</p></main><script>const camera=document.getElementById('camera');camera.onerror=()=>setTimeout(()=>camera.src='/stream.mjpg?t='+Date.now(),2000);setInterval(async()=>{try{const r=await fetch('/health');const s=await r.json();document.getElementById('status').textContent=s.ok?'实时画面 · 1280 × 720 · MJPEG':'摄像头重新连接中…'}catch{document.getElementById('status').textContent='服务连接中断…'}},3000);</script></html>'''.encode()

def capture():
    global frame, sequence, last_frame
    while True:
        process = subprocess.Popen([
            'ffmpeg', '-hide_banner', '-loglevel', 'warning',
            '-f', 'v4l2', '-input_format', 'mjpeg', '-video_size', '1280x720',
            '-framerate', '15', '-i', '/dev/video0', '-an', '-c:v', 'copy',
            '-f', 'image2pipe', 'pipe:1'
        ], stdout=subprocess.PIPE)
        buffer = b''
        try:
            while True:
                chunk = process.stdout.read1(65536)
                if not chunk:
                    break
                buffer += chunk
                while True:
                    start = buffer.find(b'\xff\xd8')
                    if start < 0:
                        buffer = buffer[-1:]
                        break
                    end = buffer.find(b'\xff\xd9', start + 2)
                    if end < 0:
                        buffer = buffer[start:]
                        break
                    jpeg = buffer[start:end + 2]
                    buffer = buffer[end + 2:]
                    with condition:
                        frame = jpeg
                        sequence += 1
                        last_frame = time.monotonic()
                        condition.notify_all()
        finally:
            process.stdout.close()
            if process.poll() is None:
                process.terminate()
            process.wait()
        time.sleep(2)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split('?', 1)[0]
        if path == '/':
            self.reply('text/html; charset=utf-8', PAGE)
        elif path == '/health':
            with condition:
                ok = frame is not None and time.monotonic() - last_frame < 5
                payload = json.dumps({'ok': ok, 'frames': sequence}).encode()
            self.reply('application/json', payload, 200 if ok else 503)
        elif path == '/snapshot.jpg':
            with condition:
                jpeg = frame if time.monotonic() - last_frame < 5 else None
            self.reply('image/jpeg', jpeg) if jpeg else self.send_error(503)
        elif path == '/stream.mjpg':
            self.send_response(200)
            self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            previous = -1
            try:
                while True:
                    with condition:
                        if not condition.wait_for(lambda: sequence != previous and frame is not None, timeout=15):
                            return
                        jpeg, previous = frame, sequence
                    self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ' + str(len(jpeg)).encode() + b'\r\n\r\n' + jpeg + b'\r\n')
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass
        else:
            self.send_error(404)

    def reply(self, content_type, payload, status=200):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(payload)

if __name__ == '__main__':
    threading.Thread(target=capture, daemon=True).start()
    server = ThreadingHTTPServer(('0.0.0.0', 8080), Handler)
    server.daemon_threads = True
    server.serve_forever()
