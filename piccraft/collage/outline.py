"""背景拼贴算法：主体轮廓识别、背景填色与图案铺排。

固定合成顺序：照片 → 非主体背景填色 → 主体轮廓描边（直线或曲线）→ 外围随机直线。
主体识别优先使用 U2-Net 分割（segmentation.py），失败时回退到背景色差启发式，支持手动框选。
"""

from dataclasses import dataclass
import math
import random

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath

import piccraft.collage.ascii_assets as ascii_assets

@dataclass(frozen=True)
class OutlineSettings:
    seed: int = 1
    pattern_color: str = "#20242b"   # 背景图案的颜色
    patterns: tuple = ()             # 用户选中的背景图案素材名，可多选；空则纯色背景
    pattern_scale: int = 5           # 图案大小 1-10（越大图案越小、越密）
    outline_style: str = "横竖线"    # 边界方式：横竖线（粗网格）/ 曲线（细分割）
    outline_detail: int = 16         # 横竖线边界的网格数（越少越粗糙）
    fill_mode: str = "白色"          # 白色 / 推荐色 / 自选色
    fill_color: str = "#ffffff"      # 推荐色或自选色的具体颜色
    fill_margin: int = 0             # 填充边界偏移：正=向外保留背景，负=向内侵入主体
    region: tuple | None = None      # 手动框选的主体范围 (nx, ny, nw, nh)


def _background_color(rgb, width, height, stride):
    border = []
    for y in range(height):
        base = y * stride
        border.append(rgb[base:base + 3])
        border.append(rgb[base + (width - 1) * 3:base + (width - 1) * 3 + 3])
    for x in range(width):
        border.append(rgb[x * 3:x * 3 + 3])
        border.append(rgb[(height - 1) * stride + x * 3:(height - 1) * stride + x * 3 + 3])
    if not border:
        return (128, 128, 128)
    return tuple(sorted(channel[c] for channel in border)[len(border) // 2] for c in range(3))


def _apply_region(mask, region, width, height):
    """按手动框选范围裁剪掩码，返回 (mask, coverage)。"""
    coverage = sum(sum(row) for row in mask) / (width * height)
    if region is None:
        return mask, coverage
    nx, ny, nw, nh = region
    x0 = max(0, min(width - 1, int(nx * width)))
    x1 = max(0, min(width, int((nx + nw) * width)))
    y0 = max(0, min(height - 1, int(ny * height)))
    y1 = max(0, min(height, int((ny + nh) * height)))
    for y in range(height):
        row = mask[y]
        for x in range(width):
            if not (x0 <= x < x1 and y0 <= y < y1):
                row[x] = 0
    area = max(1, (x1 - x0) * (y1 - y0))
    inside = sum(sum(mask[y][x] for x in range(x0, x1)) for y in range(y0, y1))
    return mask, inside / area


def _offset_mask_rows(mask, radius):
    """依半径对二值掩码做方块膨胀(radius>0)或腐蚀(radius<0)，返回每行 bytearray 掩码。"""
    if radius == 0 or not mask:
        return mask
    height = len(mask)
    width = len(mask[0]) if height else 0
    if not width:
        return mask
    r = int(abs(radius))
    if r < 1:
        return mask
    array = np.frombuffer(b"".join(mask), dtype=np.uint8).reshape(height, width)
    padded = np.pad(array, r, mode="constant")
    integral = np.zeros((padded.shape[0] + 1, padded.shape[1] + 1), dtype=np.int64)
    integral[1:, 1:] = np.cumsum(np.cumsum(padded.astype(np.int64), axis=0), axis=1)
    size = 2 * r + 1
    window = (integral[size:, size:] - integral[:height, size:]
              - integral[size:, :width] + integral[:height, :width])
    if radius > 0:
        result = window > 0
    else:
        result = window == size * size
    rows = result.astype(np.uint8)
    return [bytearray(rows[i].tobytes()) for i in range(height)]


def subject_mask(image, region=None):
    """背景色差 + 连通域的启发式主体掩码；返回 (mask, coverage)。"""
    image = image.convertToFormat(QImage.Format.Format_RGB888)
    width, height = image.width(), image.height()
    rgb = bytes(image.constBits())
    stride = image.bytesPerLine()
    background = _background_color(rgb, width, height, stride)

    differences = bytearray(width * height)
    histogram = [0] * 256
    for y in range(height):
        base = y * stride
        for x in range(width):
            pos = base + x * 3
            diff = max(abs(rgb[pos] - background[0]),
                       abs(rgb[pos + 1] - background[1]),
                       abs(rgb[pos + 2] - background[2]))
            differences[y * width + x] = diff
            histogram[diff] += 1
    target = int(len(differences) * .995)
    accumulated = 0
    peak = max(differences)
    for level in range(256):
        accumulated += histogram[level]
        if accumulated >= target:
            peak = level
            break
    threshold = max(8, min(48, int(peak * .22)))

    mask = [bytearray(width) for _ in range(height)]
    for y in range(height):
        for x in range(width):
            if differences[y * width + x] >= threshold:
                mask[y][x] = 1

    _drop_noise_components(mask, width, height)
    return _apply_region(mask, region, width, height)


def _drop_noise_components(mask, width, height):
    seen = [bytearray(width) for _ in range(height)]
    components = []
    for y in range(height):
        for x in range(width):
            if not mask[y][x] or seen[y][x]:
                continue
            stack = [(x, y)]
            seen[y][x] = 1
            pixels = []
            while stack:
                px, py = stack.pop()
                pixels.append((px, py))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        nx, ny = px + dx, py + dy
                        if 0 <= nx < width and 0 <= ny < height and mask[ny][nx] and not seen[ny][nx]:
                            seen[ny][nx] = 1
                            stack.append((nx, ny))
            components.append(pixels)
    if not components:
        return
    largest = max(len(component) for component in components)
    minimum = max(2, int(largest * .001))
    for component in components:
        xs = [p[0] for p in component]
        ys = [p[1] for p in component]
        border_line = ((min(ys) <= 1 or max(ys) >= height - 2) and max(xs) - min(xs) > width * .8
                       and max(ys) - min(ys) < height * .02)
        border_line |= ((min(xs) <= 1 or max(xs) >= width - 2) and max(ys) - min(ys) > height * .8
                        and max(xs) - min(xs) < width * .02)
        if len(component) < minimum or border_line:
            for x, y in component:
                mask[y][x] = 0


def trace_contours(mask):
    height = len(mask)
    width = len(mask[0]) if height else 0
    if not width:
        return []
    edges = {}

    def edge(start, end):
        if start != end:
            edges.setdefault(start, set()).add(end)

    for y in range(height):
        for x in range(width):
            if not mask[y][x]:
                continue
            if y == 0 or not mask[y - 1][x]:
                edge((x, y), (x + 1, y))
            if x == width - 1 or not mask[y][x + 1]:
                edge((x + 1, y), (x + 1, y + 1))
            if y == height - 1 or not mask[y + 1][x]:
                edge((x + 1, y + 1), (x, y + 1))
            if x == 0 or not mask[y][x - 1]:
                edge((x, y + 1), (x, y))
    directions = {(1, 0): 0, (0, 1): 1, (-1, 0): 2, (0, -1): 3}
    contours = []
    while edges:
        start = next(iter(edges))
        current = start
        incoming = 0
        points = [start]
        while True:
            options = edges.get(current)
            if not options:
                break

            def priority(end):
                direction = directions[(end[0] - current[0], end[1] - current[1])]
                turn = (direction - incoming) % 4
                return {1: 0, 0: 1, 3: 2, 2: 3}[turn]

            end = min(options, key=priority)
            incoming = directions[(end[0] - current[0], end[1] - current[1])]
            options.remove(end)
            if not options:
                del edges[current]
            current = end
            if current == start:
                break
            points.append(current)
        corners = []
        for index, point in enumerate(points):
            previous, following = points[index - 1], points[(index + 1) % len(points)]
            if (point[0] - previous[0]) * (following[1] - point[1]) != \
                    (point[1] - previous[1]) * (following[0] - point[0]):
                corners.append(point)
        if len(corners) >= 3:
            contours.append(corners)
    return contours


def simplify_polyline(points, tolerance):
    if len(points) < 12:
        return points

    def rdp(line):
        if len(line) < 3:
            return line
        a, b = line[0], line[-1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        denom = max(math.hypot(dx, dy), 1e-9)
        distances = [abs(dy * (p[0] - a[0]) - dx * (p[1] - a[1])) / denom for p in line[1:-1]]
        index = max(range(len(distances)), key=distances.__getitem__)
        if distances[index] <= tolerance:
            return [a, b]
        index += 1
        return rdp(line[:index + 1])[:-1] + rdp(line[index:])

    split = len(points) // 2
    return rdp(points[:split + 1])[:-1] + rdp(points[split:] + points[:1])[:-1]


def smooth_contour(points, passes=2):
    pts = list(points)
    if len(pts) < 4:
        return pts
    for _ in range(passes):
        count = len(pts)
        pts = [((pts[i - 1][0] + pts[i][0] * 2 + pts[(i + 1) % count][0]) / 4,
                (pts[i - 1][1] + pts[i][1] * 2 + pts[(i + 1) % count][1]) / 4)
               for i in range(count)]
    return pts


def _orthogonal_grid(mask, width, height, cells):
    array = np.frombuffer(b"".join(mask), dtype=np.uint8).reshape(height, width)
    ys, xs = np.nonzero(array)
    if xs.size == 0:
        return None, (0, 0, 0, 0)
    xmin, xmax = int(xs.min()), int(xs.max())
    ymin, ymax = int(ys.min()), int(ys.max())
    if xmin == xmax or ymin == ymax:
        return None, (xmin, xmax, ymin, ymax)
    span_x = xmax - xmin + 1
    span_y = ymax - ymin + 1
    gx = np.clip(((xs - xmin) * cells) // span_x, 0, cells - 1)
    gy = np.clip(((ys - ymin) * cells) // span_y, 0, cells - 1)
    grid = np.zeros((cells, cells), dtype=np.uint8)
    grid[gy, gx] = 1
    return grid, (xmin, xmax, ymin, ymax)


def orthogonal_outline(mask, width, height, cells=16):
    """用水平/竖直的阶梯折线沿主体剪影围合，仅横竖线、不做斜线，保留内凹轮廓。"""
    if not mask:
        return []
    grid, extent = _orthogonal_grid(mask, width, height, cells)
    xmin, xmax, ymin, ymax = extent
    if grid is None:
        return [(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)]
    span_x = xmax - xmin + 1
    span_y = ymax - ymin + 1
    grid_rows = [bytearray(grid[i].tobytes()) for i in range(cells)]
    contours = trace_contours(grid_rows)
    if not contours:
        return [(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)]
    largest = max(contours, key=len)
    return [(xmin + gxx / cells * span_x, ymin + gyy / cells * span_y) for gxx, gyy in largest]


def orthogonal_mask(mask, width, height, cells=16):
    """把主体的粗网格围合区域上采样成原尺寸二值掩码（每行 bytearray）。"""
    grid, extent = _orthogonal_grid(mask, width, height, cells)
    if grid is None:
        return mask
    xmin, xmax, ymin, ymax = extent
    span_x = xmax - xmin + 1
    span_y = ymax - ymin + 1
    out = np.zeros((height, width), dtype=np.uint8)
    yy = np.arange(ymin, ymax + 1)
    xx = np.arange(xmin, xmax + 1)
    gy = np.clip(((yy - ymin) * cells) // span_y, 0, cells - 1)
    gx = np.clip(((xx - xmin) * cells) // span_x, 0, cells - 1)
    out[np.ix_(yy, xx)] = grid[np.ix_(gy, gx)]
    return [bytearray(out[i].tobytes()) for i in range(height)]


def build_structure(image, settings, mask=None):
    """提取主体边界（横竖线粗网格 / 曲线细分割），归一化后缓存复用。

    mask 为可选的每行 bytearray 掩码（与 image 同尺寸）；缺省时使用启发式分割。
    """
    width, height = image.width(), image.height()
    if mask is None:
        mask, coverage = subject_mask(image, settings.region)
    else:
        mask, coverage = _apply_region(mask, settings.region, width, height)

    raw = trace_contours(mask)
    fallback = False
    if not raw and settings.region is not None:
        nx, ny, nw, nh = settings.region
        rect = [(nx, ny), (nx + nw, ny), (nx + nw, ny + nh), (nx, ny + nh)]
        raw = [[(x * width, y * height) for x, y in rect]]
        fallback = True

    is_ortho = settings.outline_style == "横竖线" and not fallback

    fine_tolerance = max(1.0, min(width, height) / 250.0)

    if is_ortho:
        # 横竖线：裁剪用粗网格围合多边形，框内原样保留照片。
        ortho = orthogonal_outline(mask, width, height, cells=settings.outline_detail)
        if settings.fill_margin:
            radius = int(abs(settings.fill_margin) / 100.0 * min(width, height) * 0.5)
            clip_base = orthogonal_mask(mask, width, height, cells=settings.outline_detail)
            clip_mask = _offset_mask_rows(clip_base, radius if settings.fill_margin > 0 else -radius)
            clip_raw = trace_contours(clip_mask) or raw
            clip_contours = [[(x / width, y / height) for x, y in contour] for contour in clip_raw]
        else:
            clip_contours = [[(x / width, y / height) for x, y in ortho]] if ortho else []
    else:
        # 曲线 / 手动回退：裁剪用细分割轮廓（可偏移）。
        clip_base = mask
        clip_mask = clip_base
        if settings.fill_margin:
            radius = int(abs(settings.fill_margin) / 100.0 * min(width, height) * 0.5)
            if radius > 0:
                clip_mask = _offset_mask_rows(clip_base, radius if settings.fill_margin > 0 else -radius)
        clip_raw = trace_contours(clip_mask)
        if not clip_raw:
            clip_raw = raw  # 偏移后掩码为空（如彻底腐蚀）时退回原始轮廓
        clip_contours = []
        for contour in clip_raw:
            clip_contour = contour if fallback else smooth_contour(simplify_polyline(contour, fine_tolerance))
            clip_contours.append([(x / width, y / height) for x, y in clip_contour])

    return {
        "clip": clip_contours,
        "coverage": coverage,
        "fallback": fallback,
    }


def _contours_to_path(contours, width, height):
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    for contour in contours:
        if not contour:
            continue
        sub = QPainterPath()
        sub.moveTo(contour[0][0] * width, contour[0][1] * height)
        for x, y in contour[1:]:
            sub.lineTo(x * width, y * height)
        sub.closeSubpath()
        path.addPath(sub)
    return path


def _draw_asset_patterns(painter, width, height, names, color, seed, scale):
    """把选中的素材在整幅图上交错平铺（主体随后覆盖，只留背景部分可见）。"""
    images = [image for image in (ascii_assets.tinted_pattern(name, color) for name in names)
              if image is not None]
    if not images:
        return

    cell = max(48.0, min(width, height) / (0.8 + max(1, scale) * 0.4))
    cols = int(math.ceil((width + cell * 0.5) / cell)) + 1
    rows = int(math.ceil(height / cell)) + 1
    rng = random.Random(f"{seed}:assets")
    start = rng.randrange(len(images))

    for j in range(rows):
        offset = cell * 0.5 if j % 2 else 0.0
        for i in range(cols):
            image = images[(start + i + j * 3) % len(images)]
            box = cell * 0.8
            factor = min(box / image.width(), box / image.height())
            draw_w, draw_h = image.width() * factor, image.height() * factor
            x = i * cell + offset + (cell - draw_w) * 0.5 + rng.uniform(-.04, .04) * cell
            y = j * cell + (cell - draw_h) * 0.5 + rng.uniform(-.04, .04) * cell
            painter.drawImage(QRectF(x, y, draw_w, draw_h), image)


def _draw_pattern_layer(painter, width, height, settings):
    if settings.patterns:
        _draw_asset_patterns(painter, width, height, settings.patterns,
                             QColor(settings.pattern_color), settings.seed, settings.pattern_scale)


def render_outline(image, settings, structure=None):
    """背景填色并铺背景图案 → 主体用原照片裁剪盖回（框内保留原图）。"""
    if image.isNull():
        raise ValueError("照片无法读取")
    if structure is None:
        structure = build_structure(image, settings)
    width, height = image.width(), image.height()

    fill_color = QColor("#ffffff") if settings.fill_mode == "白色" else QColor(settings.fill_color)
    result = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    result.fill(fill_color)

    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    # 1. 背景铺用户选中的图案素材；未选时保留纯色背景。
    _draw_pattern_layer(painter, width, height, settings)

    # 2. 主体用原照片裁剪盖回，框内保留原图。
    subject_path = _contours_to_path(structure["clip"], width, height)
    painter.save()
    painter.setClipPath(subject_path)
    painter.drawImage(0, 0, image)
    painter.restore()

    painter.end()
    return result
