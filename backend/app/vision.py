import json
import os
import threading
import time
from collections import Counter, deque
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
from .db import DATA, connect

Image.MAX_IMAGE_PIXELS = 16_000_000


class Vision:
    def __init__(self):
        cv2.setNumThreads(1)
        self.cat_proto = Path(os.getenv('CAT_DETECT_PROTO', str(DATA / 'models/cat-detector/deploy.prototxt')))
        self.cat_weights = Path(os.getenv('CAT_DETECT_MODEL', str(DATA / 'models/cat-detector/mobilenet_iter_73000.caffemodel')))
        self.cat_net = None
        self.engine = os.getenv('CAT_DETECT_ENGINE', 'ssd' if os.getenv('CAT_DETECT_MODEL') else 'haar')
        if self.engine not in ('ssd','haar'): raise RuntimeError('CAT_DETECT_ENGINE 必须为 ssd 或 haar')
        self.haar = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalcatface_extended.xml')
        self.lock = threading.Lock()
        self.session = None
        self.tracks = {}
        self.threshold = float(os.getenv('FACE_THRESHOLD', '0.82'))
        self.margin = float(os.getenv('FACE_MARGIN', '0.06'))
        self.track_ttl = float(os.getenv('FACE_TRACK_TTL', '4'))
        self.model = Path(os.getenv('FACE_MODEL', str(DATA / 'models/dinov2-small-int8.onnx')))

    def status(self):
        return {'ready': self.model.exists() and (self.engine == 'haar' or (self.cat_proto.exists() and self.cat_weights.exists())), 'model': '本地 MobileNet-SSD 猫检测 + DINOv2 档案匹配' if self.engine == 'ssd' else 'DINOv2-small INT8 + OpenCV 猫脸检测',
          'threshold': self.threshold, 'margin': self.margin, 'validation': '需用实际猫照片和视频标定，未承诺识别准确率'}

    def decode(self, raw):
        import io
        try:
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert('RGB')
            if im.width * im.height > 16_000_000:
                raise ValueError('图像过大')
            im.thumbnail((1280, 1280))
            return im
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValueError('无法读取照片，请上传 JPEG 或 PNG') from exc

    def faces(self, image):
        if self.engine == 'haar':
            return self._haar_faces(image)
        # Use the same offline MobileNet-SSD detector as the Pi live preview.
        if self.cat_net is None:
            if not self.cat_proto.exists() or not self.cat_weights.exists():
                raise RuntimeError('猫检测模型尚未安装')
            self.cat_net = cv2.dnn.readNetFromCaffe(str(self.cat_proto), str(self.cat_weights))
        array = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
        self.cat_net.setInput(cv2.dnn.blobFromImage(array, .007843, (300,300), 127.5))
        boxes=[]
        for item in self.cat_net.forward().reshape(-1,7):
            if int(item[1]) != 8 or item[2] < .45:
                continue
            coords=(item[3:7]*[image.width,image.height,image.width,image.height]).astype(int)
            x1,y1,x2,y2=coords.tolist()
            x1,y1=max(0,x1),max(0,y1)
            x2,y2=min(image.width,x2),min(image.height,y2)
            if x2-x1 >= 32 and y2-y1 >= 32:
                boxes.append([x1,y1,x2-x1,y2-y1])
        return boxes[:4]

    def _haar_faces(self, image):
        small=image.copy(); small.thumbnail((640,640))
        gray=cv2.equalizeHist(cv2.cvtColor(np.asarray(small),cv2.COLOR_RGB2GRAY))
        sh,sw=gray.shape; sx,sy=image.width/sw,image.height/sh; candidates=[]
        # 猫常会歪头；小分辨率的倾斜检测增强仍保留拒识，不回退到全图猜身份。
        for angle in (0,-20,20):
            matrix=cv2.getRotationMatrix2D((sw/2,sh/2),angle,1)
            transformed=cv2.warpAffine(gray,matrix,(sw,sh),borderMode=cv2.BORDER_REPLICATE)
            boxes=self.haar.detectMultiScale(transformed,scaleFactor=1.05,minNeighbors=4,minSize=(45,45))
            inverse=cv2.invertAffineTransform(matrix)
            for x,y,w,h in boxes:
                points=np.array([[x,y,1],[x+w,y,1],[x,y+h,1],[x+w,y+h,1]],dtype=np.float32)@inverse.T
                x1=max(0,int(points[:,0].min()*sx));y1=max(0,int(points[:,1].min()*sy))
                x2=min(image.width,int(points[:,0].max()*sx));y2=min(image.height,int(points[:,1].max()*sy))
                if x2-x1>=60 and y2-y1>=60:candidates.append([x1,y1,x2-x1,y2-y1])
        selected=[]
        for b in sorted(candidates,key=lambda b:b[2]*b[3],reverse=True):
            x,y,w,h=b
            nested=False
            for ox,oy,ow,oh in selected:
                overlap=max(0,min(x+w,ox+ow)-max(x,ox))*max(0,min(y+h,oy+oh)-max(y,oy))
                if overlap/min(w*h,ow*oh)>.55:nested=True;break
            if not nested:selected.append(b)
        return selected[:4]

    def embed(self, image):
        if not self.model.exists():
            raise RuntimeError('识别模型尚未安装，请运行 backend/scripts/download_model.py')
        if self.session is None:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1
            opts.inter_op_num_threads = 1
            self.session = ort.InferenceSession(str(self.model), opts, providers=['CPUExecutionProvider'])
        w, h = image.size
        im = image.resize((round(w * 256 / min(w, h)), round(h * 256 / min(w, h))), Image.Resampling.BICUBIC)
        left, top = (im.width - 224)//2, (im.height - 224)//2
        a = np.asarray(im.crop((left, top, left+224, top+224)), dtype=np.float32)/255
        a = (a - np.array([.485, .456, .406], dtype=np.float32))/np.array([.229, .224, .225], dtype=np.float32)
        outputs = self.session.run(None, {'pixel_values': a.transpose(2,0,1)[None]})
        # DINOv2 的最后层 CLS token；固定注册与推理使用同一特征。
        v = outputs[0][0, 0] if outputs[0].ndim == 3 else outputs[0][0]
        return (v / max(float(np.linalg.norm(v)), 1e-8)).astype(float).tolist()

    def enrollment(self, raw):
        with self.lock:
            im = self.decode(raw)
            boxes = self.faces(im)
            if len(boxes) != 1:
                raise ValueError('请上传只有一只猫的清晰照片，包含头部和主要身体，避免遮挡')
            x,y,w,h = boxes[0]
            crop = im.crop((x,y,x+w,y+h))
            if cv2.Laplacian(cv2.cvtColor(np.asarray(crop), cv2.COLOR_RGB2GRAY), cv2.CV_64F).var() < 25:
                raise ValueError('猫脸照片模糊，请重新拍摄')
            return im, self.embed(crop)

    def recognize(self, raw, device_id, owner):
        with self.lock:
            im = self.decode(raw)
            boxes = self.faces(im)
            with connect() as c:
                refs = c.execute('SELECT p.embedding,c.id,c.number FROM photos p JOIN cats c ON p.cat_id=c.id WHERE c.owner=? AND c.active=1', (owner,)).fetchall()
            now = time.monotonic()
            old = [t for t in self.tracks.get(device_id, []) if now-t['at'] < self.track_ttl]
            used, tracks, found = set(), [], []
            for box in boxes:
                x,y,w,h = box
                identity, score = None, 0.0
                if refs and self.model.exists():
                    emb = np.asarray(self.embed(im.crop((x,y,x+w,y+h))))
                    scores = {}
                    for r in refs:
                        sim = float(emb @ np.asarray(json.loads(r['embedding'])))
                        scores[r['id']] = max(scores.get(r['id'], -1), sim)
                    ranked = sorted(scores.items(), key=lambda x:x[1], reverse=True)
                    score = ranked[0][1]
                    if score >= self.threshold and (len(ranked)==1 or score-ranked[1][1] >= self.margin):
                        identity = ranked[0][0]
                candidates = []
                for k,t in enumerate(old):
                    if k in used: continue
                    ox,oy,ow,oh = t['box']
                    intersection = max(0,min(x+w,ox+ow)-max(x,ox))*max(0,min(y+h,oy+oh)-max(y,oy))
                    iou = intersection / max(w*h+ow*oh-intersection, 1)
                    if iou>.3: candidates.append((iou,k))
                history = deque(maxlen=5)
                if candidates:
                    k = max(candidates)[1]; used.add(k); history.extend(old[k]['history'])
                history.append(identity)
                votes = Counter(i for i in history if i is not None)
                stable = votes.most_common(1)[0][0] if votes and votes.most_common(1)[0][1] >= 3 and identity==votes.most_common(1)[0][0] else None
                number = next((r['number'] for r in refs if r['id']==stable),None)
                found.append({'box':box,'cat_id':stable,'number':number,'confidence':round(score,4),'state':'recognized' if stable else 'unknown'})
                tracks.append({'box':box,'history':list(history),'at':now})
            self.tracks[device_id] = tracks
            ids=Counter(f['cat_id'] for f in found if f['cat_id'] is not None)
            for f in found:
                if f['cat_id'] is not None and ids[f['cat_id']]>1:
                    f.update(cat_id=None,number=None,state='unknown')
            array = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
            for f in found:
                x,y,w,h=f['box']; color=(90,180,45) if f['cat_id'] else (50,170,235)
                cv2.rectangle(array,(x,y),(x+w,y+h),color,2)
                cv2.putText(array, f"Cat #{f['number']}" if f['cat_id'] else 'Unknown', (x,max(22,y-8)),cv2.FONT_HERSHEY_SIMPLEX,.65,color,2)
            return cv2.imencode('.jpg',array,[cv2.IMWRITE_JPEG_QUALITY,80])[1].tobytes(), found

vision = Vision()
