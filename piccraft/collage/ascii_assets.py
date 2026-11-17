"""背景拼贴素材：从 assets/background_patterns 提取透明图案用于背景平铺。

透明 PNG 直接读取 alpha；旧格式兼容按亮度提取，不重复处理已去底的素材。
"""

from piccraft.paths import PROJECT_ROOT

from pathlib import Path

import numpy as np
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage, QImageReader, QPixmap

PATTERN_DIR = PROJECT_ROOT / "assets" / "background_patterns"
SUPPORTED_SUFFIXES = (".png", ".jpg", ".jpeg", ".bmp", ".webp")
MAX_SIDE = 480            # 素材解码后的最长边，兼顾清晰度与内存
THUMB_COLOR = "#20242b"   # 素材库缩略图的默认颜色

_names = None
_alpha_cache = {}
_image_cache = {}


def pattern_names():
    """素材库中全部图案名（稳定排序）。"""
    global _names
    if _names is None:
        if PATTERN_DIR.is_dir():
            _names = sorted({path.stem for path in PATTERN_DIR.iterdir()
                             if path.suffix.lower() in SUPPORTED_SUFFIXES})
        else:
            _names = []
    return list(_names)


def _source_path(name):
    for suffix in SUPPORTED_SUFFIXES:
        candidate = PATTERN_DIR / f"{name}{suffix}"
        if candidate.is_file():
            return candidate
    return None


def pattern_alpha(name):
    """读取素材并换算为 alpha 数组，裁剪到内容范围；失败返回 None。"""
    if name in _alpha_cache:
        return _alpha_cache[name]

    alpha = None
    path = _source_path(name)
    if path is not None:
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid() and max(size.width(), size.height()) > MAX_SIDE:
            reader.setScaledSize(size.scaled(MAX_SIDE, MAX_SIDE, Qt.AspectRatioMode.KeepAspectRatio))
        image = reader.read()
        if not image.isNull():
            if image.hasAlphaChannel():
                image = image.convertToFormat(QImage.Format.Format_RGBA8888)
                width, height = image.width(), image.height()
                raw = np.frombuffer(image.constBits(), dtype=np.uint8, count=image.bytesPerLine()*height)
                alpha = raw.reshape(height,image.bytesPerLine())[:,:width*4].reshape(height,width,4)[:,:,3].copy()
                ys,xs=np.nonzero(alpha)
                alpha=alpha[ys.min():ys.max()+1,xs.min():xs.max()+1] if xs.size else None
                _alpha_cache[name]=alpha
                return alpha
            image = image.convertToFormat(QImage.Format.Format_Grayscale8)
            width, height = image.width(), image.height()
            stride = image.bytesPerLine()
            raw = np.frombuffer(image.constBits(), dtype=np.uint8, count=stride * height)
            gray = raw.reshape(height, stride)[:, :width].astype(np.int16)
            # 255-gray：白底为 0（透明）；再提亮一档，避免细笔画缩小时变淡。
            alpha = np.clip((255 - gray) * 1.8 - 20, 0, 255).astype(np.uint8)
            ys, xs = np.nonzero(alpha)
            if xs.size:
                alpha = alpha[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            else:
                alpha = None

    _alpha_cache[name] = alpha
    return alpha


def tinted_pattern(name, color):
    """把素材整体染成 color，返回带透明通道的 QImage；失败返回 None。"""
    color = QColor(color)
    key = (name, color.name())
    if key in _image_cache:
        return _image_cache[key]

    alpha = pattern_alpha(name)
    image = None
    if alpha is not None:
        height, width = alpha.shape
        rgba = np.zeros((height, width, 4), dtype=np.uint8)
        rgba[..., 0] = color.blue()
        rgba[..., 1] = color.green()
        rgba[..., 2] = color.red()
        rgba[..., 3] = alpha
        # ARGB32 在内存中按 BGRA 排列；bytes 不持有所有权，必须 copy。
        image = QImage(rgba.tobytes(), width, height, width * 4,
                       QImage.Format.Format_ARGB32).copy()

    _image_cache[key] = image
    return image


def thumbnail(name, size=92, color=THUMB_COLOR):
    """素材库缩略图。"""
    image = tinted_pattern(name, color)
    if image is None:
        return None
    return QPixmap.fromImage(image.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
