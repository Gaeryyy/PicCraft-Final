"""数据模型与可复用的归一化监控框。"""

from dataclasses import dataclass
from math import hypot
from uuid import uuid4

from PySide6.QtCore import QLineF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QImage, QPainter, QPen

from piccraft.surveillance.surveillance_invert import apply_invert_effect


@dataclass
class MonitorBox:
    """照片上的监控框；位置和尺寸均相对整张照片归一化。"""

    x: float
    y: float
    width: float
    height: float
    label: str = "FACE"
    source: str = "manual"
    confidence: float | None = None
    id: str = ""
    zoom_x: float | None = None
    zoom_y: float | None = None
    zoom_size: float | None = None  # 放大图长边占照片短边的比例

    def __post_init__(self):
        if not self.id:
            self.id = uuid4().hex
        self.x = min(1.0, max(0.0, self.x))
        self.y = min(1.0, max(0.0, self.y))
        self.width = min(1.0 - self.x, max(0.002, self.width))
        self.height = min(1.0 - self.y, max(0.002, self.height))


def frame_margin(width, height, settings):
    archive = settings.get("layout", "监控取景器") == "监控档案 / 拼贴"
    return max(8, round(min(width, height) * (0.035 if archive else 0.02)))


def _label_font(settings, scale):
    return QFont(settings.get("font", "Consolas"),
                 max(6, round(int(settings.get("font_size", 9))*scale)), QFont.Weight.Bold)


def _label_layout(rect, box, index, width, metrics, scale):
    """渲染和避让使用完全相同的多行标签边界。"""
    lines = box.label.splitlines()[:4] if box.label else []
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        lines = [f"TARGET {index+1}"]
    h = max(18, metrics.height()+4) * len(lines)
    w = min(width, max(max(map(metrics.horizontalAdvance, lines))+10*scale, 48*scale))
    top = rect.top()-h if rect.top() >= h else rect.top()
    return lines, QRectF(min(rect.left(), width-w), top, w, h)


def magnifier_size(rect, short, zoom_size):
    """按监控框的像素比例等比缩放，归一化坐标的宽高不能直接作比例。"""
    longest = max(rect.width(), rect.height())
    if zoom_size is None:
        length = min(short*.9, max(short*28/600, longest*.38))
    else:
        length = min(.9, max(.04, zoom_size))*short
    return rect.size() * (length / longest)


def _nearest_inset(target, size, bounds, occupied, gap):
    """在可用空间里找离目标中心最近的放大图位置，按障碍物边缘搜索。"""
    w, h = size.width(), size.height()
    x_min, x_max = bounds.left(), bounds.right()-w
    y_min, y_max = bounds.top(), bounds.bottom()-h
    if x_max < x_min or y_max < y_min:
        return None
    cx = target.center().x()-w/2
    cy = target.center().y()-h/2
    # 将障碍物扩展为放大图左上角的禁入区。两条相邻边之间，可用横向区间不变。
    blocks = sorted((r.left()-gap-w, r.right()+gap, r.top()-gap-h, r.bottom()+gap)
                    for r in occupied)
    rows = {min(max(cy, y_min), y_max)}
    for _, _, top, bottom in blocks:
        if y_min <= top <= y_max:
            rows.add(top)
        if y_min <= bottom <= y_max:
            rows.add(bottom)
    best = None

    def consider(start, end, y):
        nonlocal best
        x = min(max(cx, start), end)
        # 消除不同分辨率产生的浮点尾差。等距时优先横向，再优先右侧。
        score = (round(hypot(x-cx, y-cy), 6), round(abs(y-cy), 6), -x, y)
        if best is None or score < best:
            best = score

    for y in sorted(rows, key=lambda value: (abs(value-cy), value)):
        if best and round(abs(y-cy), 6) > best[0]:
            break
        # 从左向右合并本行的禁入区，每个空隙只需考察最靠近目标的位置。
        start = x_min
        for left, right, top, bottom in blocks:
            if not top < y < bottom or right <= start:
                continue
            if left > x_max:
                break
            if left >= start:
                consider(start, left, y)
            start = right
        if start <= x_max:
            consider(start, x_max, y)
    return QRectF(-best[2], best[3], w, h) if best else None


def magnifier_placements(width, height, boxes, settings):
    """手动位置优先，自动放大图就近避开所有监控框、标签和已放置的小图。"""
    if not boxes or min(width, height) <= 0 or not settings.get("magnifier", True):
        return []
    short = min(width, height)
    scale = max(1., short/600)
    # 无图形环境时仍可单独计算监控框几何位置，字体测量依赖 Qt 图形应用。
    metrics = QFontMetrics(_label_font(settings, scale)) if QGuiApplication.instance() else None
    rects = [QRectF(b.x*width, b.y*height, b.width*width, b.height*height) for b in boxes]
    occupied = list(rects)
    placed = {}
    automatic = {}
    for i, (box, rect) in enumerate(zip(boxes, rects)):
        if rect.isEmpty():
            continue
        if metrics is not None:
            _, tag = _label_layout(rect, box, i, width, metrics, scale)
            occupied.append(tag)
        size = magnifier_size(rect, short, box.zoom_size)
        if box.zoom_x is not None and box.zoom_y is not None:
            left = min(max(0., box.zoom_x*width), width-size.width())
            top = min(max(0., box.zoom_y*height), height-size.height())
            placed[i] = QRectF(left, top, size.width(), size.height())
            occupied.append(placed[i])
        else:
            automatic[i] = size

    margin = frame_margin(width, height, settings)
    frame = QRectF(0, 0, width, height)
    inner = frame.adjusted(margin, margin + height*.075, -margin, -margin - height*.045)
    clearance = max(2., (settings.get("line", 2)/2 + 1)*scale)
    for i, size in automatic.items():
        area = _nearest_inset(rects[i], size, inner, occupied, max(clearance, short*.035))
        # 拥挤时先放宽边距，再缩小。无可用位置时保留监控框，不用小图盖住它。
        if area is None:
            area = _nearest_inset(rects[i], size, frame, occupied, clearance)
        if area is None:
            # 按滑块的 1% 步长找最大可用尺寸，避免调大时反而跳到更小的尺寸。
            low, high = 4, int(max(size.width(), size.height()) * 100 / short)
            while low <= high:
                mid = (low + high) // 2
                fitted = magnifier_size(rects[i], short, mid / 100)
                candidate = _nearest_inset(rects[i], fitted, frame, occupied, clearance)
                if candidate is None:
                    high = mid - 1
                else:
                    area = candidate
                    low = mid + 1
        if area is not None:
            occupied.append(area)
            placed[i] = area
    return [(box, placed[i]) for i, box in enumerate(boxes) if i in placed]


def _connector(rect, inset):
    """沿两个中心的连线取边界交点，放大图在任一方向都不会被连线穿过。"""
    delta = inset.center() - rect.center()

    def edge(box, direction):
        factor = min(box.width() / (2*abs(delta.x())) if delta.x() else float("inf"),
                     box.height() / (2*abs(delta.y())) if delta.y() else float("inf"))
        return box.center() + delta * (direction * factor)
    return QLineF(edge(rect, 1), edge(inset, -1))


def render_surveillance(image, boxes, settings):
    """在给定分辨率上完整重绘监控作品，预览与导出共用。"""
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    width, height = image.width(), image.height()
    layout = settings.get("layout", "监控取景器")
    archive = layout == "监控档案 / 拼贴"
    margin = frame_margin(width, height, settings)
    header_h = max(24, round(height * (0.075 if archive else 0.055)))
    footer_h = max(18, round(height * (0.045 if archive else 0.035)))
    output = QImage(width, height, QImage.Format.Format_ARGB32)
    output.fill(QColor("#111720" if archive else "#080d12"))
    painter = QPainter(output)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    # Keep source pixels aligned one-to-one with normalized box coordinates;
    # HUD panels are painted over the photo so editing handles map exactly.
    frame = QRectF(0, 0, width, height)
    tone = settings.get("tone", "冷色")
    if settings.get("invert"):
        # 反选模式自带背景色彩，避免与“色调”重复叠加。
        source = apply_invert_effect(image, settings)
    elif tone == "黑白":
        source = image.convertToFormat(QImage.Format.Format_Grayscale8).convertToFormat(QImage.Format.Format_ARGB32)
    else:
        source = image
    painter.drawImage(frame, source)
    if tone == "冷色" and not settings.get("invert"):
        painter.fillRect(frame, QColor(30, 85, 140, 28))
    accent = QColor(settings.get("color", "#ff3030"))
    line_scale = max(1.0, min(width, height)/600)
    # Low intensity scan lines are deterministic, so preview and export always agree.
    scan = int(settings.get("scan", 18))
    if scan:
        painter.setPen(QPen(QColor(180, 220, 255, min(50, scan)), max(1, round(line_scale))))
        step = max(5, round(13*line_scale))
        y = int(frame.top())
        while y < frame.bottom():
            painter.drawLine(int(frame.left()), y, int(frame.right()), y)
            y += step
    if archive:
        painter.setPen(QPen(QColor(235, 240, 245, 190), max(1, round(line_scale))))
        painter.drawRect(frame.adjusted(margin, margin+header_h, -margin, -margin-footer_h))
        painter.setPen(QPen(accent, max(1, round(2*line_scale))))
        painter.drawLine(int(frame.left()), int(frame.top()-header_h*.35), int(frame.right()), int(frame.top()-header_h*.35))
    magnifiers = {box.id: area for box, area in magnifier_placements(width, height, boxes, settings)}
    painter.setFont(_label_font(settings, line_scale))
    metrics = painter.fontMetrics()
    for index, box in enumerate(boxes):
        rect = QRectF(frame.x()+box.x*frame.width(), frame.y()+box.y*frame.height(),
                      box.width*frame.width(), box.height*frame.height())
        painter.setPen(QPen(accent, max(1, settings.get("line", 2)*line_scale)))
        painter.drawRect(rect)
        corner = max(5*line_scale, min(rect.width(), rect.height())*.1)
        for x, y, sx, sy in ((rect.left(),rect.top(),1,1),(rect.right(),rect.top(),-1,1),
                             (rect.left(),rect.bottom(),1,-1),(rect.right(),rect.bottom(),-1,-1)):
            painter.drawLine(int(x),int(y),int(x+sx*corner),int(y))
            painter.drawLine(int(x),int(y),int(x),int(y+sy*corner))
        lines, label = _label_layout(rect, box, index, width, metrics, line_scale)
        tag_h = label.height()/len(lines)
        for row, line in enumerate(lines):
            tag = QRectF(label.left(), label.top()+row*tag_h, label.width(), tag_h)
            painter.fillRect(tag, accent)
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(tag.adjusted(5*line_scale, 0, -3*line_scale, 0),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, line)
        inset = magnifiers.get(box.id)
        if inset is not None:
            crop = rect.intersected(frame)
            if crop.width() > 1 and crop.height() > 1:
                painter.drawImage(inset, source, crop)
                painter.setPen(QPen(accent, max(1, 2*line_scale))); painter.drawRect(inset)
                if not rect.intersects(inset):
                    painter.drawLine(_connector(rect, inset))
    painter.setPen(QPen(accent, max(1, line_scale)))
    painter.setFont(QFont("Consolas", max(7, round(10*line_scale)), QFont.Weight.Bold))
    camera = settings.get("camera", "CAMERA 0.2")
    timestamp = settings.get("timestamp", "23:12:07")
    painter.drawText(QRectF(margin, margin, width*.62, header_h), Qt.AlignmentFlag.AlignVCenter, camera)
    painter.drawText(QRectF(width*.65, margin, width*.33-margin, header_h),
                     Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, timestamp)
    painter.setPen(QPen(QColor(220, 230, 240, 190), max(1, line_scale)))
    footer = "EVIDENCE FILE  /  SUBJECT TRACKING" if archive else "CCTV 01  ·  SYSTEM UPDATE"
    painter.drawText(QRectF(margin, height-margin-footer_h, width-2*margin, footer_h),
                     Qt.AlignmentFlag.AlignVCenter, footer)
    if settings.get("warning", True):
        painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor("#ffd21f"))
        warning = QRectF(frame.right()-28*line_scale, frame.top()+12*line_scale, 22*line_scale, 20*line_scale)
        painter.drawPolygon([warning.topLeft(), warning.topRight(), warning.bottomRight()])
        painter.setPen(QColor("#171717")); painter.drawText(warning, Qt.AlignmentFlag.AlignCenter, "!")
    painter.end()
    return output
