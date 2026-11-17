"""数据模型与可复用的归一化监控框。"""

from dataclasses import dataclass
from uuid import uuid4

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen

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
    zoom_size: float | None = None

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


def magnifier_placements(width, height, boxes, settings):
    """每个框的放大图矩形（图像像素坐标）；手动位置优先，其余自动排布避免重叠。"""
    if not settings.get("magnifier", True):
        return []
    margin = frame_margin(width, height, settings)
    line_scale = max(1.0, min(width, height)/600)
    gap = max(6, round(8*line_scale))
    anchor_x, anchor_y = width-margin*.25, height-margin*.25
    placed, occupied = [], []
    for box in boxes:
        if box.zoom_size is None:
            side = max(28*line_scale, min(box.width*width, box.height*height)*.38)
        else:
            side = min(max(24*line_scale, box.zoom_size*min(width, height)), min(width, height)*.9)
        if box.zoom_x is None or box.zoom_y is None:
            left, top = anchor_x-side, anchor_y-side
            while any(QRectF(left-gap, top-gap, side+2*gap, side+2*gap).intersects(area) for area in occupied):
                left -= side+gap
                if left < margin:
                    left, top = anchor_x-side, top-side-gap
                if top < margin:
                    left, top = margin, margin
                    break
        else:
            left = min(max(0.0, box.zoom_x*width), width-side)
            top = min(max(0.0, box.zoom_y*height), height-side)
        area = QRectF(left, top, side, side)
        occupied.append(area)
        placed.append((box, area))
    return placed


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
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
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
    magnifiers = magnifier_placements(width, height, boxes, settings)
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
        lines = [line for line in (box.label or f"TARGET {index+1}").splitlines()][:4]
        while lines and not lines[-1].strip():
            lines.pop()
        if not lines:
            lines = [f"TARGET {index+1}"]
        font = QFont(settings.get("font", "Consolas"),
                     max(6, round(int(settings.get("font_size", 9))*line_scale)), QFont.Weight.Bold)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        tag_h = max(18, metrics.height()+4)
        tag_w = min(frame.width(), max(max(metrics.horizontalAdvance(line) for line in lines)+10*line_scale,
                                       48*line_scale))
        # 标签优先叠放在框上方；顶部空间不足时改为向下排，避免跑出画面。
        top = rect.top()-tag_h*len(lines) if rect.top()-frame.top() >= tag_h*len(lines) else rect.top()
        left = min(rect.left(), frame.right()-tag_w)
        for row, line in enumerate(lines):
            tag = QRectF(left, top+row*tag_h, tag_w, tag_h)
            painter.fillRect(tag, accent)
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(tag.adjusted(5*line_scale, 0, -3*line_scale, 0),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, line)
        if index < len(magnifiers):
            inset = magnifiers[index][1]
            crop = rect.intersected(frame)
            if crop.width() > 1 and crop.height() > 1:
                painter.drawImage(inset, source, crop)
                painter.setPen(QPen(accent, max(1, 2*line_scale))); painter.drawRect(inset)
                painter.drawLine(rect.right(), rect.center().y(), inset.left(), inset.center().y())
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
