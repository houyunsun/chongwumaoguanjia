import colorsys
import os
from pathlib import Path
import time
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent

def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    area = max(0, x2-x1) * max(0, y2-y1)
    return area / max(1, (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - area)

class Detector:
    def __init__(self):
        cv2.setNumThreads(3)
        self.net = cv2.dnn.readNetFromCaffe(os.getenv('CAT_DETECT_PROTO',str(ROOT.parent/'models/cat-detector/deploy.prototxt')), os.getenv('CAT_DETECT_MODEL',str(ROOT.parent/'models/cat-detector/mobilenet_iter_73000.caffemodel')))
        self.tracks = []
        self.next_id = 1
        self.font = ImageFont.truetype('/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf',22)
        self.latin_font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',22)

    def detect(self, image):
        height, width = image.shape[:2]
        self.net.setInput(cv2.dnn.blobFromImage(image, 0.007843, (300,300), 127.5))
        output = self.net.forward().reshape(-1,7)
        detections = []
        for item in output:
            if int(item[1]) != 8 or item[2] < 0.45:
                continue
            box = (item[3:7] * [width,height,width,height]).astype(int)
            box[0::2] = np.clip(box[0::2], 0, width-1)
            box[1::2] = np.clip(box[1::2], 0, height-1)
            x1,y1,x2,y2 = box.tolist()
            if x2 <= x1 or y2 <= y1:
                continue
            hsv = cv2.cvtColor(image[y1:y2,x1:x2], cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv],[0,1],None,[16,16],[0,180,0,256])
            cv2.normalize(hist,hist)
            detections.append({'bbox': box.tolist(), 'confidence': float(item[2]), 'hist':hist})
        return detections

    def update(self, detections):
        now = time.monotonic()
        self.tracks = [t for t in self.tracks if now-t['seen'] < 4]
        pairs = []
        for i,track in enumerate(self.tracks):
            for j,det in enumerate(detections):
                overlap = iou(track['bbox'],det['bbox'])
                appearance = cv2.compareHist(track['hist'],det['hist'],cv2.HISTCMP_BHATTACHARYYA)
                if overlap > 0.15 and appearance < 0.7:
                    pairs.append((0.65*(1-overlap)+0.35*appearance,i,j))
        used_tracks, used_dets = set(),set()
        active = []
        for cost,i,j in sorted(pairs):
            if i in used_tracks or j in used_dets:
                continue
            used_tracks.add(i); used_dets.add(j)
            self.tracks[i].update(detections[j],seen=now)
            active.append(self.tracks[i])
        for j,det in enumerate(detections):
            if j not in used_dets:
                track = dict(det, id=self.next_id, seen=now)
                self.next_id += 1
                self.tracks.append(track)
                active.append(track)
        return active

    def annotate(self, image, tracks):
        labels = []
        for track in tracks:
            x1,y1,x2,y2 = track['bbox']
            rgb = colorsys.hsv_to_rgb((track['id']*0.381966)%1,0.8,1)
            color = tuple(int(c*255) for c in reversed(rgb))
            cv2.rectangle(image,(x1,y1),(x2,y2),color,3)
            labels.append((x1,y1,'猫 #{}  {:.0%}'.format(track['id'],track['confidence']),tuple(reversed(color))))
        if labels:
            pil = Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB))
            draw = ImageDraw.Draw(pil)
            for x,y,label,color in labels:
                suffix = label.removeprefix('猫')
                bounds = draw.textbbox((0,0),suffix,font=self.latin_font)
                tw,th = bounds[2]-bounds[0]+24,max(24,bounds[3]-bounds[1])
                x = max(0,min(x,image.shape[1]-tw-12))
                top = max(0,y-th-16)
                draw.rectangle((x,top,x+tw+12,top+th+14),fill=color)
                draw.text((x+6,top+5),'猫',font=self.font,fill='white')
                draw.text((x+30,top+6),suffix,font=self.latin_font,fill='white')
            image = cv2.cvtColor(np.asarray(pil),cv2.COLOR_RGB2BGR)
        return image
