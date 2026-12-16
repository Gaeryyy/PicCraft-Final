"""镂空拼接算法：同一形状裁切原图、填色，并搬移对应碎片。"""

from dataclasses import InitVar, dataclass, replace
import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QTransform
from piccraft.hollow.icon_shapes import PREFIX, asset_path, is_readable_shape


@dataclass(frozen=True)
class ManualCutout:
    key: str
    rect: tuple
    # 兼容旧的构造参数，但不把添加时的样式写入选区或撤销历史。
    shape: InitVar[str | None] = None
    text: InitVar[str | None] = None
    font_family: InitVar[str | None] = None


@dataclass(frozen=True)
class HollowSettings:
    seed: int = 1
    distribution: str = "均衡镂空"
    shape: str = "水滴"
    text: str = "LOVE"
    scale: int = 100
    placement: str = "对称镂空"
    side: str = "右"
    ratio: int = 100
    color: str = "#000000"
    symmetry: str = "严格模式"
    count: int = 20
    font_family: str = "Microsoft YaHei"
    source_region: tuple | None = None
    target_region: tuple | None = None
    manual: tuple = ()
    excluded: tuple = ()
    hidden_fragments: tuple = ()
    allow_overlap: bool = True


@dataclass
class Cutout:
    key: str
    path: QPainterPath
    shape: str


@dataclass
class SceneCutout:
    key: str
    source: QPainterPath
    destination: QPainterPath


def normalized_region(region, width, height):
    if region is None:
        return QRectF(0, 0, width, height)
    x, y, w, h = region
    return QRectF(x*width, y*height, w*width, h*height).intersected(QRectF(0,0,width,height))


def fit_shape(path, rect):
    bounds = path.boundingRect()
    factor = min(rect.width()/bounds.width(), rect.height()/bounds.height())
    transform = QTransform()
    transform.translate(rect.center().x()-bounds.width()*factor/2,
                        rect.center().y()-bounds.height()*factor/2)
    transform.scale(factor, factor)
    transform.translate(-bounds.x(), -bounds.y())
    return transform.map(path)


def shape_path(shape, text="LOVE", font_family="Microsoft YaHei"):
    path = QPainterPath()
    if shape.startswith(PREFIX):
        path = QPainterPath(asset_path(shape))
    elif shape == "圆点":
        path.addEllipse(QRectF(0, 0, 1, 1))
    elif shape == "爱心":
        path.moveTo(.5, 1)
        path.cubicTo(-.65, .25, .15, -.45, .5, .22)
        path.cubicTo(.85, -.45, 1.65, .25, .5, 1)
        path.closeSubpath()
    elif shape == "水滴":
        path.moveTo(.5, 0)
        path.cubicTo(.42, .28, .08, .66, .12, .83)
        path.cubicTo(.18, 1.12, .82, 1.12, .88, .83)
        path.cubicTo(.92, .66, .58, .28, .5, 0)
        path.closeSubpath()
    elif shape == "星星":
        for i in range(10):
            angle = -math.pi / 2 + i * math.pi / 5
            radius = .5 if i % 2 == 0 else .22
            point = QPointF(.5 + radius * math.cos(angle), .5 + radius * math.sin(angle))
            path.moveTo(point) if i == 0 else path.lineTo(point)
        path.closeSubpath()
    elif shape == "音符":
        path.addEllipse(QRectF(.02, .65, .43, .3))
        path.addRect(QRectF(.34, .08, .11, .72))
        path.addRect(QRectF(.40, .08, .52, .12))
        path.addRect(QRectF(.81, .08, .11, .58))
        path.addEllipse(QRectF(.49, .53, .43, .3))
        path = path.simplified()
    elif shape == "文字":
        font = QFont(font_family)
        font.setPixelSize(100)
        path.addText(0, 0, font, text)
    else:
        raise ValueError("未知的镂空图案")
    bounds = path.boundingRect()
    if bounds.isEmpty():
        raise ValueError("请输入能显示的文字")
    # 统一高度为 1，保留图形及文字的宽高比。
    transform = QTransform()
    transform.scale(1 / bounds.height(), 1 / bounds.height())
    transform.translate(-bounds.x(), -bounds.y())
    return transform.map(path)


def cutout_instances(width, height, settings):
    """使用归一化坐标，保证预览与高清导出复用布局。"""
    unit = min(width, height) / 1000
    width, height = width / unit, height / unit
    rng = random.Random(settings.seed)
    shape = shape_path(settings.shape, settings.text, settings.font_family)
    aspect = shape.boundingRect().width()
    base = min(width, height) * .095 * settings.scale / 100
    center_x, center_y = rng.uniform(.28, .72), rng.uniform(.28, .72)
    accepted = []
    occupied = []
    manual_occupied = []
    count = max(0, min(60, settings.count))
    region = normalized_region(settings.source_region, width, height) if settings.distribution == "集中镂空" else QRectF(0,0,width,height)
    if region.isEmpty():
        return
    columns = max(1, math.ceil(math.sqrt(count * region.width() / region.height())))
    rows = max(1, math.ceil(count / columns))
    cells = list(range(columns * rows))
    rng.shuffle(cells)
    for index in range(count):
        factor = rng.uniform(.55, 1.2)
        h = base * factor
        w = h * aspect
        fit = min(1, width * .30 / max(w, 1), height * .30 / max(h, 1),
                  region.width()/max(w,1), region.height()/max(h,1))
        w, h = w * fit, h * fit
        chosen = None
        balanced = settings.distribution == "均衡镂空"
        for attempt in range(1 if balanced else 160):
            if settings.distribution == "均衡镂空" or settings.source_region is not None:
                x = ((cells[index] % columns) + rng.uniform(.08, .92)) / columns
                y = ((cells[index] // columns) + rng.uniform(.08, .92)) / rows
            else:
                x, y = rng.gauss(center_x, .17), rng.gauss(center_y, .17)
            if balanced:
                # 锚点不依赖图案宽高；靠边时缩小图案，而不是移动中心。
                x,y = x*region.width(),y*region.height()
                edge_fit = min(1,2*min(x,region.width()-x)/w,2*min(y,region.height()-y)/h)
                w,h = w*edge_fit,h*edge_fit
            else:
                x = max(w/2, min(region.width()-w/2, x*region.width()))
                y = max(h/2, min(region.height()-h/2, y*region.height()))
            # 只按中心距离选位置，不让大小或图案变化触发重新排版。
            candidate = QRectF(region.x()+x-w/2,region.y()+y-h/2,w,h)
            if not settings.allow_overlap and any(candidate.intersects(other) for other in occupied):
                continue
            if balanced or attempt == 159 or not any(((x-ox)/region.width())**2 + ((y-oy)/region.height())**2 < (.04 * min(1, math.sqrt(20/max(1,count))))**2 for ox,oy in accepted):
                chosen = candidate
                accepted.append((x, y))
                occupied.append(chosen)
                if f"auto:{index}" not in settings.excluded:
                    manual_occupied.append(chosen)
                break
        if chosen is None:
            continue
        transform = QTransform()
        transform.translate(chosen.x(), chosen.y())
        transform.scale(h, h)
        yield Cutout(f"auto:{index}", QTransform.fromScale(unit,unit).map(transform.map(shape)), settings.shape)
    for manual in settings.manual:
        rect = normalized_region(manual.rect, width, height)
        if rect.isEmpty():
            continue
        if settings.distribution == "集中镂空" and settings.source_region:
            rect = rect.intersected(region)
            if rect.isEmpty():
                continue
        # 手动添加仅保存位置与容纳尺寸，图案、文字和字体跟随当前全局选择。
        path = fit_shape(shape,rect)
        bounds = path.boundingRect()
        if not settings.allow_overlap and any(bounds.intersects(other) for other in manual_occupied):
            continue
        if manual.key not in settings.excluded:
            manual_occupied.append(bounds)
        yield Cutout(manual.key,QTransform.fromScale(unit,unit).map(path),settings.shape)


def cutout_paths(width, height, settings):
    for item in cutout_instances(width,height,settings):
        if item.key not in settings.excluded:
            yield item.path


def canvas_geometry(width, height, settings):
    ratio = min(100, settings.ratio) / 100 if settings.placement == "对称镂空" else settings.ratio / 100
    horizontal = settings.side in ("左", "右")
    panel_w = max(1, round(width * ratio)) if horizontal else width
    panel_h = height if horizontal else max(1, round(height * ratio))
    photo_x = panel_w if settings.side == "左" else 0
    photo_y = panel_h if settings.side == "上" else 0
    panel_x = width if settings.side == "右" else 0
    panel_y = height if settings.side == "下" else 0
    size = (width + panel_w, height) if horizontal else (width, height + panel_h)
    return size, QPointF(photo_x, photo_y), QRectF(panel_x, panel_y, panel_w, panel_h)


def render_hollow(image, settings, with_layout=False):
    if image.isNull():
        raise ValueError("照片无法读取")
    width, height = image.width(), image.height()
    # 对称模式始终在等大色块上排版，最后从外边缘裁切，不移动或压缩碎片。
    drawing_settings = replace(settings, ratio=100) if settings.placement == "对称镂空" else settings
    size, photo_origin, panel = canvas_geometry(width, height, drawing_settings)
    result = QImage(*size, QImage.Format.Format_ARGB32_Premultiplied)
    if result.isNull():
        raise MemoryError("图片过大，无法创建拼接画布。请尝试较小的照片。")
    color = QColor(settings.color)
    result.fill(color)
    painter = QPainter(result)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawImage(photo_origin, image)
    destinations = []
    scene = []
    target_area = normalized_region(settings.target_region, panel.width(), panel.height()) if settings.distribution == "集中镂空" else QRectF(0,0,panel.width(),panel.height())
    target_area.translate(panel.topLeft())
    for item in cutout_instances(width, height, settings):
        path = item.path
        source_path = QTransform.fromTranslate(photo_origin.x(),photo_origin.y()).map(path)
        transform = QTransform()
        if settings.placement == "对称镂空":
            bounds = path.boundingRect()
            if is_readable_shape(item.shape) and settings.symmetry == "文字特殊模式":
                target_x = width - bounds.right() if settings.side in ("左", "右") else bounds.x()
                target_y = height - bounds.bottom() if settings.side in ("上", "下") else bounds.y()
                transform.translate(panel.x() + target_x - bounds.x(), panel.y() + target_y - bounds.y())
            elif settings.side in ("左", "右"):
                transform.translate(panel.x() + width, panel.y())
                transform.scale(-1, 1)
            else:
                transform.translate(panel.x(), panel.y() + height)
                transform.scale(1, -1)
        else:
            rng = random.Random(f"{settings.seed}:{item.key}")
            bounds = path.boundingRect()
            fit = min(1., target_area.width() / bounds.width(), target_area.height() / bounds.height())
            target_w, target_h = bounds.width() * fit, bounds.height() * fit
            # 有限次数避让；空间紧张时选择重叠最少的候选，避免死循环。
            best = None
            balanced = settings.distribution == "均衡镂空"
            for _ in range(1 if balanced else 120):
                if balanced:
                    cx = target_area.width()*rng.uniform(.02,.98)
                    cy = target_area.height()*rng.uniform(.02,.98)
                    edge_fit = min(1,2*min(cx,target_area.width()-cx)/target_w,
                                   2*min(cy,target_area.height()-cy)/target_h)
                    fit *= edge_fit
                    target_w,target_h = bounds.width()*fit,bounds.height()*fit
                    x,y = target_area.x()+cx-target_w/2,target_area.y()+cy-target_h/2
                else:
                    x = target_area.x() + rng.uniform(0, max(0, target_area.width() - target_w))
                    y = target_area.y() + rng.uniform(0, max(0, target_area.height() - target_h))
                rect = QRectF(x, y, target_w, target_h)
                overlap = sum(rect.intersected(other).width() * rect.intersected(other).height()
                              for other in destinations if rect.intersects(other))
                if best is None or overlap < best[0]:
                    best = (overlap, rect)
                if overlap == 0:
                    break
            target = best[1]
            if not settings.allow_overlap and best[0] > 1e-8:
                continue
            destinations.append(target)
            transform.translate(target.x(), target.y())
            transform.scale(fit, fit)
            transform.translate(-bounds.x(), -bounds.y())
        if item.key in settings.excluded:
            continue
        painter.fillPath(source_path, color)
        if item.key in settings.hidden_fragments:
            scene.append(SceneCutout(item.key,source_path,QPainterPath()))
            continue
        destination = transform.map(path)
        panel_path = QPainterPath()
        panel_path.addRect(panel)
        scene.append(SceneCutout(item.key,source_path,destination.intersected(panel_path)))
        painter.save()
        painter.setClipRect(panel)
        painter.setTransform(transform)
        painter.setClipPath(path, Qt.ClipOperation.IntersectClip)
        painter.drawImage(0, 0, image)
        painter.restore()
    painter.end()
    if settings.placement == "对称镂空" and settings.ratio < 100:
        cropped_size, _, _ = canvas_geometry(width, height, settings)
        x = size[0] - cropped_size[0] if settings.side == "左" else 0
        y = size[1] - cropped_size[1] if settings.side == "上" else 0
        result = result.copy(x, y, *cropped_size)
        shift = QTransform.fromTranslate(-x,-y)
        scene = [SceneCutout(item.key,shift.map(item.source),shift.map(item.destination)) for item in scene]
    if with_layout:
        canvas = QPainterPath()
        canvas.addRect(QRectF(0,0,result.width(),result.height()))
        scene = [SceneCutout(item.key,item.source.intersected(canvas),item.destination.intersected(canvas)) for item in scene]
        return result, scene
    return result
