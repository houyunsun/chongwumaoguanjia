# Offline cat detector

MobileNet-SSD Caffe deploy model, downloaded from the original project:
https://github.com/chuanqi305/MobileNet-SSD

Cat is VOC class 8; deployment confidence threshold 0.45. The model detects cats, not their persistent identity. The included project LICENSE is MIT.

SHA-256:

- deploy.prototxt: 2d180f723b3109e21f8287f6b3c691390d07b60eed998327cd3259ffa0e50608
- mobilenet_iter_73000.caffemodel: 52eed8be80522c152a17fb56740de705b79881bde1a167e0e747310523685fc7

These files are packaged with the source and transferred before the service starts. No runtime model downloads are performed.
