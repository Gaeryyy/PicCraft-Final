"""数码故障：基于选区蒙版的压缩故障风格渲染（numpy + OpenCV）。"""

import random

import cv2
import numpy as np
from PySide6.QtGui import QImage

# 预设参数均以图像短边为基准换算像素，保证预览和原尺寸导出构图一致。
PRESETS = {
    "tear": dict(band=.004, shift=.045, block=.022, rgb=.004, streak=.12,
                 sort=0, vortex=False),
    "smear": dict(band=.004, shift=.085, block=0, rgb=.002, streak=.85,
                  sort=150, vortex=False),
    "vortex": dict(band=.003, shift=.025, block=.012, rgb=.003, streak=.25,
                   sort=135, vortex=True),
}

PRESET_LABELS = {
    "tear": "块状撕裂",
    "smear": "长条拖影",
    "vortex": "像素漩涡",
}


def defaults():
    return {
        "preset": "tear", "mode": "sky", "rects": [], "direction": "h",
        "strength": 0.7, "block_px": 22, "rgb_px": 4, "streak": 30,
        "noise": 10, "protect_face": False, "face_rects": [],
        "seed": random.SystemRandom().randrange(1, 2**31),
    }


def qimage_to_array(image):
    converted = image.convertToFormat(QImage.Format.Format_RGBA8888)
    width, height = converted.width(), converted.height()
    buffer = np.frombuffer(converted.constBits(), np.uint8, count=converted.sizeInBytes())
    return buffer.reshape(height, converted.bytesPerLine())[:, :width*4].reshape(
        height, width, 4).copy()


def array_to_qimage(array):
    array = np.ascontiguousarray(array)
    height, width = array.shape[:2]
    return QImage(array.data, width, height, width*4,
                  QImage.Format.Format_RGBA8888).copy()


def _manual_mask(height, width, rects):
    mask = np.zeros((height, width), np.uint8)
    for rect in rects or ():
        x, y, rw, rh = rect
        left = max(0, min(width-1, round(x*width)))
        top = max(0, min(height-1, round(y*height)))
        right = max(left+1, min(width, round((x+rw)*width)))
        bottom = max(top+1, min(height, round((y+rh)*height)))
        mask[top:bottom, left:right] = 255
    return mask


def _sky_mask(rgb):
    """HSV 启发式天空/云层识别；不需要模型，失败时由调用方回退手动框选。"""
    height, width = rgb.shape[:2]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    hue, saturation, value = cv2.split(hsv)
    sky = ((hue > 85) & (hue < 140) & (saturation > 20) & (value > 80)) | \
          ((value > 190) & (saturation < 45))
    sky[:int(height*.04)] = False
    sky[int(height*.72):] = False
    mask = (sky.astype(np.uint8)*255)
    kernel = np.ones((7, 7), np.uint8)
    mask = cv2.morphologyEx(cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel),
                            cv2.MORPH_CLOSE, np.ones((23, 23), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    result = np.zeros_like(mask)
    for index in range(1, count):
        if stats[index, cv2.CC_STAT_AREA] > height*width*.012:
            result[labels == index] = 255
    return result


def _roughen(mask, seed):
    """打碎选区边缘，避免矩形直角，同时羽化以便与照片自然衔接。"""
    height, width = mask.shape
    rng = np.random.default_rng(seed)
    small = rng.random((max(2, height//40), max(2, width//40))).astype(np.float32)
    noise = cv2.resize(small, (width, height), interpolation=cv2.INTER_CUBIC)
    noise = (noise-noise.min())/(noise.max()-noise.min()+1e-6)
    eroded = cv2.erode(mask, np.ones((max(3, height//100),)*2, np.uint8))
    keep = (noise > .28) | (eroded > 127)
    rough = np.where((mask > 127) & keep, 255, 0).astype(np.uint8)
    rough = cv2.morphologyEx(rough, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    sigma = max(1.0, min(height, width)/260)
    feathered = cv2.GaussianBlur(rough, (0, 0), sigma)
    return np.where(mask > 127, feathered, 0).astype(np.uint8)


def mask_for(image, settings):
    return _mask_from_array(qimage_to_array(image), settings)


def _mask_from_array(array, settings):
    rgb = array[:, :, :3]
    if settings.get("mode", "sky") == "sky":
        mask = _sky_mask(rgb)
    else:
        mask = _manual_mask(array.shape[0], array.shape[1], settings.get("rects"))
    if not mask.any():
        return np.zeros_like(mask)
    return _roughen(mask, int(settings.get("seed", 1)))


def sky_coverage(image, settings=None):
    array = qimage_to_array(image)
    mask = _sky_mask(array[:, :, :3])
    return float((mask > 127).mean())


def _shift_rows(rgb, rng, band, max_shift):
    result = rgb.copy()
    height = rgb.shape[0]
    for top in range(0, height, band):
        dx = int(rng.integers(-max_shift, max_shift+1))
        if dx:
            result[top:top+band] = np.roll(rgb[top:top+band], dx, axis=1)
    return result


def _streaks(rgb, rng, band, chance, length_ratio):
    result = rgb.copy()
    height, width = rgb.shape[:2]
    for top in range(0, height, band):
        if rng.random() >= chance:
            continue
        source = int(rng.integers(0, width-1))
        length = max(1, int(width*length_ratio))
        start = int(rng.integers(0, max(1, width-length)))
        patch = rgb[top:top+band, source:source+2]
        if not patch.size:
            continue
        tiled = np.take(patch, np.arange(length)//2 % 2, axis=1)
        result[top:top+band, start:start+length] = tiled[:, :length]
    return result


def _block_copy(rgb, mask, rng, block, strength):
    result = rgb.copy()
    height, width = rgb.shape[:2]
    rows, columns = np.where(mask > 127)
    if not rows.size:
        return result
    top, bottom, left, right = rows.min(), rows.max(), columns.min(), columns.max()
    for y in range(top, bottom, block):
        for x in range(left, right, block):
            if rng.random() > strength:
                continue
            source_y = int(np.clip(y+rng.integers(-block*3, block*3+1),
                                   0, max(0, height-block)))
            source_x = int(np.clip(x+rng.integers(-block*3, block*3+1),
                                   0, max(0, width-block)))
            block_h = min(block, bottom-y+1, height-source_y)
            block_w = min(block, right-x+1, width-source_x)
            if block_h <= 0 or block_w <= 0:
                continue
            patch = rgb[source_y:source_y+block_h, source_x:source_x+block_w]
            patch = (np.round(patch/32)*32).clip(0, 255).astype(np.uint8)
            result[y:y+block_h, x:x+block_w] = patch
    return result


def _rgb_split(rgb, shift):
    if not shift:
        return rgb
    result = rgb.copy()
    shifted_r = np.roll(rgb[:, :, 0], shift, axis=1).astype(np.uint16)
    shifted_b = np.roll(rgb[:, :, 2], -shift, axis=1).astype(np.uint16)
    result[:, :, 0] = np.maximum(rgb[:, :, 0], shifted_r)
    result[:, :, 2] = np.maximum(rgb[:, :, 2], shifted_b)
    return result


def _pixel_sort(rgb, mask, threshold):
    result = rgb.copy()
    height = rgb.shape[0]
    luminance = (rgb[:, :, 0]*.299+rgb[:, :, 1]*.587+rgb[:, :, 2]*.114)
    rows = np.where((mask > 127).any(axis=1))[0]
    for y in rows:
        columns = np.where(mask[y] > 127)[0]
        if columns.size < 8:
            continue
        breaks = np.where(np.diff(columns) > 1)[0]
        for run in np.split(columns, breaks+1):
            if run.size < 8 or luminance[y, run].mean() < threshold:
                continue
            result[y, run] = rgb[y, run[np.argsort(luminance[y, run])]]
    return result


def _swirl(rgb, mask, angle, seed):
    height, width = rgb.shape[:2]
    rows, columns = np.where(mask > 127)
    if not rows.size:
        return rgb
    center_x = float(columns.mean())
    center_y = float(rows.mean())
    radius = max(float(np.ptp(rows)), float(np.ptp(columns)))*.75+1
    grid_y, grid_x = np.mgrid[0:height, 0:width].astype(np.float32)
    offset_x = grid_x-center_x
    offset_y = grid_y-center_y
    distance = np.sqrt(offset_x**2+offset_y**2)
    rng = np.random.default_rng(seed ^ 0x5F3759DF)
    wobble = 1+rng.normal(0, .06, size=distance.shape).astype(np.float32)
    twist = np.clip(1-distance/radius, 0, 1)**2*angle*(mask/255)*wobble
    cos, sin = np.cos(twist), np.sin(twist)
    map_x = (offset_x*cos-offset_y*sin+center_x).astype(np.float32)
    map_y = (offset_x*sin+offset_y*cos+center_y).astype(np.float32)
    return cv2.remap(rgb, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def _post(rgb, mask, rng, noise):
    result = rgb.astype(np.int16)
    if noise > 0:
        grain = rng.normal(0, noise*.6, size=(rgb.shape[0], rgb.shape[1], 1)).astype(np.int16)
        result += grain
    result[1::3] = (result[1::3]*.9).astype(np.int16)
    return np.clip(result, 0, 255).astype(np.uint8)


def _pipeline(rgb, mask, settings, seed):
    preset = PRESETS.get(settings.get("preset", "tear"), PRESETS["tear"])
    height, width = rgb.shape[:2]
    short = min(height, width)/1000
    strength = max(0.0, min(1.0, float(settings.get("strength", .7))))
    band = max(2, round(short*preset["band"]*1000))
    shift = max(1, round(short*preset["shift"]*1000*strength))
    block = max(4, round(float(settings.get("block_px", 22))*short))
    rgb_shift = round(float(settings.get("rgb_px", 4))*short)
    streak = float(settings.get("streak", 30))/100
    direction = settings.get("direction", "h")
    rng = np.random.default_rng(seed)

    result = rgb.copy()
    if preset["vortex"]:
        result = _swirl(result, mask, .9+strength*.8, seed)
    if direction in ("h", "diag"):
        result = _shift_rows(result, rng, band, shift if direction == "h" else max(1, shift//2))
        result = _streaks(result, rng, band, preset["streak"]*streak/100*3, .35+.5*streak)
    if direction in ("v", "diag"):
        result = _shift_rows(result.transpose(1, 0, 2),
                             rng, band, shift if direction == "v" else max(1, shift//2)).transpose(1, 0, 2)
        result = _streaks(result.transpose(1, 0, 2), rng, band,
                          preset["streak"]*streak/100*3, .35+.5*streak).transpose(1, 0, 2)
    if preset["block"] and block >= 4:
        result = _block_copy(result, mask, rng, block, .35+strength*.5)
    if preset["sort"]:
        result = _pixel_sort(result, mask, preset["sort"])
    result = _rgb_split(result, rgb_shift)
    return _post(result, mask, rng, float(settings.get("noise", 10))/100*28)


def _protect_faces(mask, rects):
    """把人脸椭圆区域从蒙版中挖掉，保证故障不覆盖人脸。"""
    if not rects or not mask.any():
        return mask
    height, width = mask.shape
    for x, y, rw, rh in rects:
        center_x, center_y = (x+rw/2)*width, (y+rh/2)*height
        radius_x = max(1.0, rw*width*.78)
        radius_y = max(1.0, rh*height*.92)
        left = max(0, int(center_x-radius_x))
        right = min(width, int(center_x+radius_x)+1)
        top = max(0, int(center_y-radius_y))
        bottom = min(height, int(center_y+radius_y)+1)
        if right <= left or bottom <= top:
            continue
        ys, xs = np.ogrid[top:bottom, left:right]
        region = ((xs-center_x)/radius_x)**2+((ys-center_y)/radius_y)**2 <= 1
        mask[top:bottom, left:right][region] = 0
    return mask


def _composite(array, masks, settings):
    """逐块选区渲染并混合；每块使用不同 seed，故障形态互不相同。"""
    rgb = array[:, :, :3]
    output = array.copy()
    seed = int(settings.get("seed", 1))
    for index, mask in enumerate(masks):
        if not mask.any():
            continue
        glitched = _pipeline(rgb, mask, settings, seed + index*7919)
        blend = (mask.astype(np.float32)/255)[:, :, None]
        current = output[:, :, :3]
        layer = (glitched*blend+current*(1-blend)).astype(np.uint8)
        active = mask > 0
        current[active] = layer[active]
    return array_to_qimage(output)


def render_glitch(image, settings=None):
    """按蒙版渲染；选区为空或识别失败时返回原图副本。"""
    settings = settings or defaults()
    array = qimage_to_array(image)
    height, width = array.shape[:2]
    seed = int(settings.get("seed", 1))
    protect = bool(settings.get("protect_face", False))
    faces = settings.get("face_rects") or []
    if settings.get("mode", "sky") == "sky":
        mask = _mask_from_array(array, settings)
        if protect:
            mask = _protect_faces(mask, faces)
        if not mask.any():
            return image.copy()
        masks = [mask]
    else:
        masks = []
        for index, rect in enumerate(settings.get("rects") or ()):
            mask = _manual_mask(height, width, [rect])
            if mask.any():
                mask = _roughen(mask, seed + index*7919)
                if protect:
                    mask = _protect_faces(mask, faces)
                if mask.any():
                    masks.append(mask)
        if not masks:
            return image.copy()
    return _composite(array, masks, settings)
