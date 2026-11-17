"""读取离线矢量图案；不依赖原始下载图片。"""

from piccraft.paths import PROJECT_ROOT

from functools import lru_cache
import json
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap, QPolygonF


ASSET_DIRECTORY = PROJECT_ROOT / "assets" / "hollow_shapes" / "imported"
PREFIX = "素材 · "


@lru_cache(maxsize=1)
def asset_catalog():
    catalog = ASSET_DIRECTORY / "catalog.json"
    return tuple(json.loads(catalog.read_text(encoding="utf-8"))) if catalog.exists() else ()


def asset_names():
    return [PREFIX + item["label"] for item in asset_catalog()]


def asset_metadata(name):
    return next((item for item in asset_catalog() if PREFIX + item["label"] == name), None)


def is_readable_shape(name):
    item = asset_metadata(name)
    return name == "文字" or bool(item and item["readable"])


@lru_cache(maxsize=64)
def asset_path(name):
    item = asset_metadata(name)
    if item is None:
        raise ValueError("未找到该镂空素材")
    data = json.loads((ASSET_DIRECTORY / item["file"]).read_text(encoding="utf-8"))
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    for contour in data["contours"]:
        path.addPolygon(QPolygonF([QPointF(x,y) for x,y in contour]))
        path.closeSubpath()
    if path.isEmpty():
        raise ValueError("镂空素材轮廓为空")
    return path


def shape_icon(path, size=36):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    bounds = path.boundingRect()
    scale = (size-4) / max(bounds.width(), bounds.height())
    painter.translate((size-bounds.width()*scale)/2, (size-bounds.height()*scale)/2)
    painter.scale(scale, scale)
    painter.translate(-bounds.x(), -bounds.y())
    painter.fillPath(path, QColor("#25282d"))
    painter.end()
    return QIcon(pixmap)
