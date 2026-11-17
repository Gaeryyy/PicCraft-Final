"""MobileSAM ONNX 框提示分割，CPU 离线推理，复用最近一张图的编码。"""

from piccraft.paths import PROJECT_ROOT
from pathlib import Path
import hashlib
import os
import threading

import cv2
import numpy as np
import onnxruntime as ort
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

MODELS=PROJECT_ROOT/'assets/models'
_lock=threading.Lock()
_encoder=_decoder=None
_cache_key=_embedding=None


def available():
    return all((MODELS/name).is_file() for name in ('mobile_sam_image_encoder.onnx','sam_mask_decoder_single.onnx'))


def _sessions():
    global _encoder,_decoder
    if _encoder is None:
        opts=ort.SessionOptions();opts.intra_op_num_threads=min(4,os.cpu_count() or 2)
        _encoder=ort.InferenceSession(str(MODELS/'mobile_sam_image_encoder.onnx'),opts,providers=['CPUExecutionProvider'])
        _decoder=ort.InferenceSession(str(MODELS/'sam_mask_decoder_single.onnx'),opts,providers=['CPUExecutionProvider'])
    return _encoder,_decoder


def extract_subject_masks(image,boxes):
    if image.isNull():raise ValueError('输入照片为空')
    if not boxes:raise ValueError('请先框选要提取的人脸、人体或物体')
    if not available():raise FileNotFoundError('缺少 MobileSAM 本地模型，请运行 tools/download_subject_models.py')
    # 限制输出蒙版尺寸；导出按原图尺寸缩放，避免高像素照片产生巨量中间张量。
    work=(image.scaled(1024,1024,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
          if max(image.width(),image.height())>1024 else image).convertToFormat(QImage.Format.Format_RGB888)
    width,height=work.width(),work.height()
    raw=np.frombuffer(work.constBits(),np.uint8).reshape(height,work.bytesPerLine())[:,:width*3]
    rgb=raw.reshape(height,width,3).copy()
    key=hashlib.sha256(rgb.tobytes()+f'{width},{height}'.encode()).digest()
    factor=1024/max(width,height)
    resized=cv2.resize(rgb,(int(width*factor+.5),int(height*factor+.5)),interpolation=cv2.INTER_LINEAR).astype(np.float32)
    global _cache_key,_embedding
    with _lock:
        encoder,decoder=_sessions()
        if _cache_key!=key:
            _embedding=encoder.run(None,{'input_image':resized})[0]
            _cache_key=key
        merged=np.zeros((height,width),np.uint8);failed=0
        for box in boxes:
            coords=np.array([[[box.x*width,box.y*height],[(box.x+box.width)*width,(box.y+box.height)*height]]],np.float32)
            coords[:,:,0]*=resized.shape[1]/width;coords[:,:,1]*=resized.shape[0]/height
            masks,_,_=decoder.run(None,dict(image_embeddings=_embedding,point_coords=coords,
                point_labels=np.array([[2,3]],np.float32),mask_input=np.zeros((1,1,256,256),np.float32),
                has_mask_input=np.zeros(1,np.float32),orig_im_size=np.array([height,width],np.float32)))
            binary=(masks[0,0]>0).astype(np.uint8)*255
            if not np.any(binary):failed+=1;continue
            merged=np.maximum(merged,binary)
        if not np.any(merged):raise ValueError('未找到主体，请重新框选或直接使用涂抹修正')
    return QImage(merged.data,width,height,merged.strides[0],QImage.Format.Format_Grayscale8).copy(),failed
