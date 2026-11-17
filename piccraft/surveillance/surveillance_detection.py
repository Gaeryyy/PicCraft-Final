"""YuNet 深度人脸检测：本地模型、CPU 推理、兼容中文路径。"""

from piccraft.paths import PROJECT_ROOT

from pathlib import Path

import cv2
import numpy as np
from PySide6.QtGui import QImage


def detect_faces(image: QImage):
    """Return face boxes as normalized (x, y, width, height) tuples."""
    if image.isNull():
        raise ValueError("输入照片为空")
    rgb = image.convertToFormat(QImage.Format.Format_RGB888)
    width, height = rgb.width(), rgb.height()
    # 每行按 4 字节对齐，宽度乘 3 后可能需要补齐，直接 reshape 会失败。
    stride = rgb.bytesPerLine()
    raw = np.frombuffer(rgb.bits(), dtype=np.uint8, count=stride*height)
    pixels = raw.reshape(height, stride)[:, :width*3].reshape(height, width, 3)
    bgr = cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR)
    scale = min(1.0, 1280/max(width,height))
    if scale < 1:
        bgr=cv2.resize(bgr,(max(1,round(width*scale)),max(1,round(height*scale))))
    current_h,current_w=bgr.shape[:2]
    model=PROJECT_ROOT/'assets/models/face_detection_yunet_2023mar.onnx'
    if not model.is_file():raise FileNotFoundError('缺少 YuNet 本地模型，请运行 tools/download_subject_models.py')
    # 通过内存读模型，避开 OpenCV Windows 路径编码问题。
    detector=cv2.FaceDetectorYN.create('onnx',np.frombuffer(model.read_bytes(),np.uint8),
        np.empty(0,np.uint8),(current_w,current_h),.75,.3,5000)
    _,found=detector.detect(bgr)
    result=[]
    for face in (() if found is None else found):
        x,y,w,h=face[:4]
        left,top=max(0,float(x)/current_w),max(0,float(y)/current_h)
        right,bottom=min(1,float(x+w)/current_w),min(1,float(y+h)/current_h)
        if right>left and bottom>top:result.append((left,top,right-left,bottom-top))
    return result
