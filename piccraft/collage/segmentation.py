"""U2-Net 主体分割：离线运行、本地权重、返回与原图同尺寸的二值掩码。

模型为 U2-Net (u2netp, ONNX)，采用前景/背景二分类显著性分割，人物与物体通用。
输入 320x320，letterbox 缩放；输出经 sigmoid 归一化后以 0.5 阈值二值化。
"""

from piccraft.paths import PROJECT_ROOT

from pathlib import Path
import threading

import numpy as np
from PIL import Image
import onnxruntime as ort
from PySide6.QtGui import QImage

MODEL_PATH = PROJECT_ROOT / "assets" / "models" / "u2netp.onnx"
INPUT_SIZE = 320
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

_session = None
_session_lock = threading.Lock()
_init_lock = threading.Lock()


def available():
    return MODEL_PATH.exists()


def _get_session():
    global _session
    with _init_lock:
        if _session is not None:
            return _session
        if not MODEL_PATH.exists():
            raise FileNotFoundError(f"缺少主体分割模型权重：{MODEL_PATH}")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, min(4, (__import__('os').cpu_count() or 2)))
        _session = ort.InferenceSession(str(MODEL_PATH), sess_options=opts,
                                        providers=["CPUExecutionProvider"])
    return _session


def _qimage_to_rgb(qimage):
    image = qimage.convertToFormat(QImage.Format.Format_RGB888)
    width, height = image.width(), image.height()
    buf = np.frombuffer(bytes(image.constBits()), dtype=np.uint8)
    buf = buf.reshape(height, image.bytesPerLine())[:, :width * 3].reshape(height, width, 3)
    return Image.fromarray(buf, "RGB")


def _preprocess(pil_rgb):
    width, height = pil_rgb.size
    scale = INPUT_SIZE / max(width, height)
    new_w, new_h = max(1, int(round(width * scale))), max(1, int(round(height * scale)))
    resized = pil_rgb.resize((new_w, new_h), Image.BILINEAR)
    canvas = Image.new("RGB", (INPUT_SIZE, INPUT_SIZE), (0, 0, 0))
    dx, dy = (INPUT_SIZE - new_w) // 2, (INPUT_SIZE - new_h) // 2
    canvas.paste(resized, (dx, dy))
    arr = np.asarray(canvas, dtype=np.float32) / 255.0
    arr = (arr - MEAN) / STD
    tensor = arr.transpose(2, 0, 1)[None].astype(np.float32)
    return tensor, (dx, dy, new_w, new_h)


def segment_mask(qimage):
    """返回与原图等尺寸的布尔掩码 (H, W)。"""
    pil_rgb = _qimage_to_rgb(qimage)
    width, height = pil_rgb.size
    tensor, (dx, dy, new_w, new_h) = _preprocess(pil_rgb)

    session = _get_session()
    input_name = session.get_inputs()[0].name
    output_name = session.get_outputs()[0].name
    with _session_lock:
        pred = session.run([output_name], {input_name: tensor})[0]

    mask = np.asarray(pred[0, 0], dtype=np.float32)
    low, high = mask.min(), mask.max()
    if high - low > 1e-6:
        mask = (mask - low) / (high - low)
    mask = mask[dy:dy + new_h, dx:dx + new_w]
    mask = Image.fromarray((mask * 255).astype(np.uint8), "L").resize((width, height), Image.BILINEAR)
    return np.asarray(mask) > 127


def resize_mask(mask_np, width, height):
    """按最近邻缩放二值掩码到目标尺寸。"""
    if mask_np.shape[1] == width and mask_np.shape[0] == height:
        return mask_np
    image = Image.fromarray(mask_np.astype(np.uint8) * 255, "L")
    image = image.resize((width, height), Image.NEAREST)
    return np.asarray(image) > 127


def as_rows(mask_np):
    """布尔掩码 (H, W) 转为每行 bytearray 的列表，供轮廓追踪使用。"""
    return [bytearray(row.astype(np.uint8).tobytes()) for row in mask_np]
