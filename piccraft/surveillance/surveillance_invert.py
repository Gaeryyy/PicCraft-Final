"""数码监控的“反选”效果：主体符号化，背景模糊/变色。

主体蒙版由 MobileSAM 或用户涂抹提供；本文件保留旧 GrabCut 算法作为对照工具。
背景与符号渲染只依赖 Qt（配色取自 palette.py），预览与原尺寸导出共用同一套参数。
"""

import math
import random

import cv2
import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter

from piccraft.common.palette import harmonious_colors


WORK_LIMIT = 800
BLOCK_CHARS = "█▓▒░▙▟▛▜▚▞"
ASCII_CHARS = "#%&@*+=-/\\|<>[]{}()!?$^~"
CODE_CHARS = "{}[]();:=<>/*&|!01"
MIX_CHARS = "abceghikmnopqrsuvwxyz0123456789<>/|"
SYMBOL_STYLES = ("方块", "ASCII 符号", "代码")
BACKGROUND_COLORS = ("原色", "原色减淡", "黑白", "随机适配色")
SUBJECT_BASE_COLOR = "#f4f2ed"
_NOISE = None


def _rgb_array(image):
    """QImage → RGB888 numpy 数组，处理每行 4 字节对齐的补齐。

    必须复制：np.frombuffer 只引用 QImage 的缓冲区，转换后的临时图释放后数据会失效。
    """
    rgb = image.convertToFormat(QImage.Format.Format_RGB888)
    width, height = rgb.width(), rgb.height()
    stride = rgb.bytesPerLine()
    raw = np.frombuffer(rgb.bits(), dtype=np.uint8, count=stride*height)
    return raw.reshape(height, stride)[:, :width*3].reshape(height, width, 3).copy()


def _trim_background_tint(binary, pixels, rect):
    """去掉与框外背景色几乎相同的区域。

    GrabCut 偶尔把地面阴影、墙面渐变判成主体，形成大块粘连；只有框外背景本身较均匀时
    才按背景色裁剪，避免在复杂背景上误删主体，裁剪过度时整块放弃。
    """
    height, width = binary.shape[:2]
    left, top, right, bottom = rect
    band = max(3, round(min(width, height)*.03))
    edge = np.ones((height, width), bool)
    edge[band:height-band, band:width-band] = False
    outside = np.ones((height, width), bool)
    outside[max(0, top-band):min(height, bottom+band),
            max(0, left-band):min(width, right+band)] = False
    sample = pixels[outside] if outside.sum() > 200 else pixels[edge]
    if not len(sample):
        return binary
    references = np.median(sample, axis=0)
    if np.mean(np.std(sample.astype(np.float32), axis=0)) > 24:
        return binary
    similar = np.linalg.norm(pixels.astype(np.float32)-references, axis=2) < 45
    trimmed = binary.copy()
    trimmed[similar] = 0
    if trimmed.mean() < binary.mean()*.45:
        return binary
    return trimmed


def _work_pixels(image):
    """把照片缩到工作尺寸，多个主体框共用同一份像素，避免重复缩放。"""
    pixels = _rgb_array(image)
    height, width = pixels.shape[:2]
    scale = min(1.0, WORK_LIMIT/max(width, height))
    if scale < 1:
        pixels = cv2.resize(pixels, (max(1, round(width*scale)), max(1, round(height*scale))),
                            interpolation=cv2.INTER_AREA)
    return pixels


def _box_mask(pixels, box):
    """在单个归一化框内运行 GrabCut，返回与工作图同尺寸的灰度数值蒙版。"""
    work_h, work_w = pixels.shape[:2]
    pad = max(2, round(min(work_w, work_h)*.02))
    left = max(1, round(box.x*work_w)-pad)
    top = max(1, round(box.y*work_h)-pad)
    right = min(work_w-1, round((box.x+box.width)*work_w)+pad)
    bottom = min(work_h-1, round((box.y+box.height)*work_h)+pad)
    if right-left < 6 or bottom-top < 6:
        raise ValueError("主体框太小，请框住完整主体后重试")
    mask = np.zeros((work_h, work_w), np.uint8)
    background_model = np.zeros((1, 65), np.float64)
    foreground_model = np.zeros((1, 65), np.float64)
    cv2.grabCut(cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR), mask,
                (left, top, right-left, bottom-top),
                background_model, foreground_model, 5, cv2.GC_INIT_WITH_RECT)
    binary = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    binary = _trim_background_tint(binary, pixels, (left, top, right, bottom))
    kernel = np.ones((3, 3), np.uint8)
    binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel, iterations=2)
    binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel, iterations=1)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    if count > 1:
        largest = 1+int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        binary = np.where(labels == largest, 255, 0).astype(np.uint8)
    # GrabCut 常把主体内部纹理判成背景；只保外轮廓并填满内部空洞。
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise ValueError("未提取到主体，请让框略大于主体后重试")
    filled = np.zeros_like(binary)
    cv2.drawContours(filled, contours, -1, 255, thickness=cv2.FILLED)
    if filled.mean() < .2:
        raise ValueError("未提取到主体，请让框略大于主体后重试")
    return cv2.GaussianBlur(filled, (0, 0), max(1.0, min(work_w, work_h)*.003))


def _mask_image(soft):
    height, width = soft.shape[:2]
    return QImage(soft.data, width, height, soft.strides[0],
                  QImage.Format.Format_Grayscale8).copy()


def extract_subject_mask(image, box):
    """从单个主体框内提取主体，返回与照片同比例的灰度蒙版（主体为白）。

    GrabCut 只在缩小后的工作图上运行，以控制 CPU 耗时；结果按比例缩放即可用于
    预览和原尺寸导出。框必须大体包住主体，框外的像素一律视为背景。
    """
    if image.isNull():
        raise ValueError("输入照片为空")
    return _mask_image(_box_mask(_work_pixels(image), box))


def extract_subject_masks(image, boxes):
    """在多个独立主体框内分别提取并合并主体。

    返回 ``(蒙版, 失败框数)``；单个框失败不会拖垮其余框，全部失败时抛出第一个错误。
    """
    if image.isNull():
        raise ValueError("输入照片为空")
    if not boxes:
        raise ValueError("未框选主体，请先框选")
    pixels = _work_pixels(image)
    masks = []
    first_error = None
    for box in boxes:
        try:
            masks.append(_box_mask(pixels, box))
        except ValueError as error:
            first_error = first_error or str(error)
    if not masks:
        raise ValueError(first_error or "未提取到主体，请让框略大于主体后重试")
    combined = masks[0]
    for mask in masks[1:]:
        combined = np.maximum(combined, mask)
    return _mask_image(combined), len(boxes)-len(masks)


def adapted_tint(image, seed=7, previous=None):
    """从照片主色里挑一个稳定的背景适配色。"""
    candidates = harmonious_colors(image)
    rng = random.Random(seed)
    pool = [color for color in candidates if color != previous] or candidates
    return rng.choice(pool) if pool else "#d8d2c8"


def has_subject(mask):
    """全黑蒙版（例如手动擦空后）也表示没有主体，忽略每行的对齐填充字节。"""
    if mask is None or mask.isNull():
        return False
    gray = mask.convertToFormat(QImage.Format.Format_Grayscale8)
    rows = np.frombuffer(gray.constBits(), np.uint8).reshape(gray.height(), gray.bytesPerLine())
    return bool(rows[:, :gray.width()].any())


def _background_layer(image, settings, mask):
    width, height = image.width(), image.height()
    blur = max(0, min(100, int(settings.get("bg_blur", 0))))
    if blur and mask is not None:
        # 缩小再放大近似高斯模糊，避免每次重绘做逐像素卷积。
        factor = 1+blur/100*24
        layer = image.scaled(max(1, round(width/factor)), max(1, round(height/factor)),
                             Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        layer = layer.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        if not settings.get("subject_base", True):
            # 符号之间透出的主体保持清晰，只有蒙版以外使用模糊图。
            subject = QImage(image)
            subject.setAlphaChannel(mask)
            painter = QPainter(layer)
            painter.drawImage(0, 0, subject)
            painter.end()
    else:
        layer = image.copy()
    mode = settings.get("bg_color", "原色")
    if mode == "黑白":
        layer = layer.convertToFormat(QImage.Format.Format_Grayscale8)
        layer = layer.convertToFormat(QImage.Format.Format_ARGB32)
    elif mode == "原色减淡":
        painter = QPainter(layer)
        painter.fillRect(layer.rect(), QColor(255, 255, 255, 96))
        painter.end()
    elif mode == "随机适配色":
        tint = QColor(settings.get("bg_tint") or adapted_tint(image, settings.get("seed", 7)))
        layer = layer.convertToFormat(QImage.Format.Format_Grayscale8)
        layer = layer.convertToFormat(QImage.Format.Format_ARGB32)
        painter = QPainter(layer)
        painter.fillRect(layer.rect(), QColor(tint.red(), tint.green(), tint.blue(), 96))
        painter.end()
    return layer


def _mask_solid_layer(mask, width, height, color):
    """把灰度蒙版当作透明度，生成一块纯色剪影。"""
    scaled = mask.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    scaled = scaled.convertToFormat(QImage.Format.Format_Grayscale8)
    stride = scaled.bytesPerLine()
    alpha = np.frombuffer(scaled.bits(), np.uint8, count=stride*height)
    alpha = alpha.reshape(height, stride)[:, :width]
    pixels = np.empty((height, width, 4), np.uint8)
    pixels[..., 0] = color.blue()
    pixels[..., 1] = color.green()
    pixels[..., 2] = color.red()
    pixels[..., 3] = alpha
    return QImage(pixels.data, width, height, width*4, QImage.Format.Format_ARGB32).copy()


def _draw_letter(painter, x, y, cell, font, accent, style, rng):
    chars = MIX_CHARS if style == "方块" else (ASCII_CHARS if style == "ASCII 符号" else CODE_CHARS)
    font.setPixelSize(max(5, round(cell*.62)))
    painter.setFont(font)
    painter.setPen(accent)
    painter.drawText(QRectF(x, y, cell, cell), Qt.AlignmentFlag.AlignCenter, rng.choice(chars))
    painter.setPen(Qt.PenStyle.NoPen)


def draw_subject_blocks(painter, mask, settings, width, height):
    """按蒙版覆盖率画方块主体：核心满块，边缘逐级碎成小方块/字符，内部随机留空。"""
    if mask is None or mask.isNull():
        return
    short = min(width, height)
    cell = max(4, round(short*max(.006, min(.06, float(settings.get("block", 16))/1000))))
    cols = max(1, math.ceil(width/cell))
    rows = max(1, math.ceil(height/cell))
    sampled = mask.scaled(cols, rows, Qt.AspectRatioMode.IgnoreAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
    sampled = sampled.convertToFormat(QImage.Format.Format_Grayscale8)
    rng = random.Random(int(settings.get("seed", 7)))
    accent = QColor(settings.get("color", "#ff3030"))
    style = settings.get("symbols", "方块")
    gap = max(0.0, min(.8, float(settings.get("gap", 15))/100))
    letter_ratio = {"方块": .12, "ASCII 符号": .45, "代码": .55}.get(style, .12)
    font = QFont(settings.get("font", "Consolas"))
    font.setBold(True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(accent)
    for row in range(rows):
        for col in range(cols):
            coverage = sampled.pixelColor(col, row).redF()
            if coverage < .05:
                continue
            # 轮廓外侧按覆盖率快速变稀，形成参考图里的像素溶解过渡。
            if coverage < .3 and rng.random() > coverage*2.8:
                continue
            if rng.random() < gap:
                continue
            if rng.random() < letter_ratio:
                _draw_letter(painter, col*cell, row*cell, cell, font, accent, style, rng)
                continue
            if coverage >= .5:
                size = cell*.88
                if coverage < .72 and rng.random() < .3:
                    size *= .58
                left = col*cell+(cell-size)/2
                top = row*cell+(cell-size)/2
            else:
                size = cell*(.52 if coverage >= .3 else .4)
                left = col*cell+rng.uniform(0, cell-size)
                top = row*cell+rng.uniform(0, cell-size)
            painter.drawRect(QRectF(left, top, size, size))


def _noise_image():
    """缓存的 192×192 灰噪点，叠加在背景上模拟胶片颗粒。"""
    global _NOISE
    if _NOISE is None:
        level = np.random.default_rng(11).integers(0, 256, (192, 192), dtype=np.uint8)
        pixels = np.empty((192, 192, 4), np.uint8)
        pixels[..., 0] = level
        pixels[..., 1] = level
        pixels[..., 2] = level
        pixels[..., 3] = 24
        _NOISE = QImage(pixels.data, 192, 192, 192*4,
                        QImage.Format.Format_ARGB32).copy()
    return _NOISE


def apply_invert_effect(image, settings, mask=None):
    """有有效主体选区后才启用背景模糊，背景配色和颗粒仍可独立调整。"""
    mask = mask if mask is not None else settings.get("subject_mask")
    if not has_subject(mask):
        mask = None
    width, height = image.width(), image.height()
    output = QImage(width, height, QImage.Format.Format_ARGB32)
    output.fill(Qt.GlobalColor.transparent)
    painter = QPainter(output)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawImage(0, 0, _background_layer(image, settings, mask))
    if settings.get("bg_grain", True):
        painter.fillRect(QRectF(0, 0, width, height), QBrush(_noise_image()))
    if settings.get("bg_mask", False):
        painter.fillRect(QRectF(0, 0, width, height), QColor(10, 14, 20, 66))
    if settings.get("subject_base", True) and mask is not None:
        base = QColor(settings.get("subject_base_color", SUBJECT_BASE_COLOR))
        painter.drawImage(0, 0, _mask_solid_layer(mask, width, height, base))
    if mask is not None:
        # 符号不能溢出已修正的主体选区，否则擦除的背景仍可能被大方块盖住。
        symbols=QImage(width,height,QImage.Format.Format_ARGB32_Premultiplied)
        symbols.fill(Qt.GlobalColor.transparent)
        symbol_painter=QPainter(symbols)
        draw_subject_blocks(symbol_painter,mask,settings,width,height)
        symbol_painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        symbol_painter.drawImage(0,0,_mask_solid_layer(mask,width,height,QColor('#ffffff')))
        symbol_painter.end()
        painter.drawImage(0,0,symbols)
    painter.end()
    return output
