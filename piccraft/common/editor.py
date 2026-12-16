"""各模式共用的图片预览、关闭确认与导出流程。"""

import os
import re
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QImageWriter, QPainter, QPen
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMainWindow,
    QMessageBox, QPushButton, QSlider, QVBoxLayout, QWidget,
)

from piccraft.common.comparison import PreviewComparison


PARAMETER_COUNTS = (3, 3, 4, 3, 5)


def discard_dialog(parent, title, question, detail):
    """关闭确认默认保留编辑，Esc 和窗口关闭按钮等同于 No。"""
    box = QMessageBox(QMessageBox.Icon.Question, title, question,
                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, parent)
    box.setInformativeText(detail)
    box.setDefaultButton(QMessageBox.StandardButton.No)
    box.setEscapeButton(QMessageBox.StandardButton.No)
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    return box


class ImagePreview(QWidget):
    """可缩放拖拽的图片画布，所有交互坐标转换到图片像素。"""

    rectangleSelected = Signal(QRectF)
    pointClicked = Signal(QPointF)
    operationCanceled = Signal()

    def __init__(self, image, parent=None):
        super().__init__(parent)
        self.image = image
        self.comparison = None
        self.setMinimumSize(260, 220)
        self.zoom = 1.
        self.pan = QPointF()
        self.tool = "pan"
        self.allowed_rect = None
        self.regions = []
        self._press = None
        self._rubber = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        toolbar = QWidget(self)
        toolbar.setStyleSheet("QPushButton { padding: 0; text-align: center; }")
        self.toolbar = toolbar
        buttons = QVBoxLayout(toolbar)
        buttons.setContentsMargins(0,0,0,0)
        buttons.setSpacing(6)
        for title, action in (("+",lambda: self.zoom_by(1.25)), ("−",lambda: self.zoom_by(.8)), ("适应",self.fit_view)):
            button = QPushButton(title)
            button.setFixedSize(44,34)
            button.clicked.connect(action)
            buttons.addWidget(button)
        self.zoom_label = QLabel("100%")
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        buttons.addWidget(self.zoom_label)
        self.toolbar.setFixedSize(46,155)

    def viewport_rect(self):
        return QRectF(self.rect()).adjusted(12,12,-64,-12)

    def image_rect(self):
        area = self.viewport_rect()
        scale = min(area.width()/self.image.width(),area.height()/self.image.height()) * self.zoom
        size = QPointF(self.image.width()*scale,self.image.height()*scale)
        center = area.center()+self.pan
        return QRectF(center.x()-size.x()/2,center.y()-size.y()/2,size.x(),size.y())

    def to_image(self, point):
        rect = self.image_rect()
        return QPointF((point.x()-rect.x())*self.image.width()/rect.width(),
                       (point.y()-rect.y())*self.image.height()/rect.height())

    def to_widget_rect(self, rect):
        target = self.image_rect()
        scale = target.width()/self.image.width()
        return QRectF(target.x()+rect.x()*scale,target.y()+rect.y()*scale,rect.width()*scale,rect.height()*scale)

    def zoom_by(self, factor, anchor=None):
        anchor = anchor or self.viewport_rect().center()
        point = self.to_image(anchor)
        self.zoom = max(.25,min(8.,self.zoom*factor))
        rect = self.image_rect()
        scale = rect.width()/self.image.width()
        self.pan += anchor-QPointF(rect.x()+point.x()*scale,rect.y()+point.y()*scale)
        self.zoom_label.setText(f"{round(self.zoom*100)}%")
        self.update()

    def fit_view(self):
        self.zoom = 1.
        self.pan = QPointF()
        self.zoom_label.setText("100%")
        self.update()

    def set_tool(self, tool="pan", allowed=None):
        if tool != "pan" and self.comparison:
            self.comparison.split_button.setChecked(False)
        self.tool = tool
        self.allowed_rect = allowed
        self._press = self._rubber = None
        self.setCursor(Qt.CursorShape.OpenHandCursor if tool == "pan" else Qt.CursorShape.CrossCursor)
        self.update()

    def resizeEvent(self,event):
        self.toolbar.move(self.width()-52,8)
        super().resizeEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#eef0f3"))
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setClipRect(self.viewport_rect())
        if self.comparison and self.comparison.active:
            self.comparison.paint(painter)
            return
        painter.drawImage(self.image_rect(), self.effect_image())
        self.paint_overlays(painter)

    def effect_image(self):
        return self.image

    def paint_overlays(self, painter):
        painter.setPen(QPen(QColor("#356fce"),1.5,Qt.PenStyle.DashLine))
        for rect in self.regions:
            painter.drawRect(self.to_widget_rect(rect))
        if self.allowed_rect:
            painter.drawRect(self.to_widget_rect(self.allowed_rect))
        if self._rubber:
            rect = self.to_widget_rect(self._rubber)
            painter.fillRect(rect,QColor(50,110,210,45))
            painter.drawRect(rect)

    def mousePressEvent(self,event):
        if event.button() != Qt.MouseButton.LeftButton or not self.viewport_rect().contains(event.position()) or not self.image_rect().contains(event.position()):
            return
        self.setFocus()
        if self.tool == "delete":
            self.pointClicked.emit(self.to_image(event.position()))
            return
        self._press = event.position()
        if self.tool == "rect":
            self._rubber = QRectF(self.to_image(event.position()),self.to_image(event.position()))
        else:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self,event):
        if self._press is None:
            return
        if self.tool == "pan":
            self.pan += event.position()-self._press
            self._press = event.position()
        elif self.tool == "rect":
            bounds = self.allowed_rect or QRectF(0,0,self.image.width(),self.image.height())
            self._rubber = QRectF(self.to_image(self._press),self.to_image(event.position())).normalized().intersected(bounds)
        self.update()

    def mouseReleaseEvent(self,event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        rectangle = self._rubber
        self._press = self._rubber = None
        if self.tool == "rect" and rectangle and rectangle.width()>1 and rectangle.height()>1:
            self.set_tool("pan")
            self.rectangleSelected.emit(rectangle)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor if self.tool == "pan" else Qt.CursorShape.CrossCursor)
        self.update()

    def wheelEvent(self,event):
        self.zoom_by(1.15 if event.angleDelta().y()>0 else 1/1.15,event.position())
        event.accept()

    def keyPressEvent(self,event):
        if event.key() == Qt.Key.Key_Escape:
            self.set_tool("pan")
            self.operationCanceled.emit()
        else:
            super().keyPressEvent(event)


class EditorWindow(QMainWindow):
    editingDiscarded = Signal()
    preview_class = ImagePreview
    upscale_preview = False

    def __init__(self, image, image_path, mode_index, mode_name, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.image_path = Path(image_path)
        self.mode_index = mode_index
        self.source_cache_key = image.cacheKey()
        self._back_dialog = None
        self._discard_confirmed = False
        self.preview_source = image
        if self.upscale_preview or max(image.width(), image.height()) > 1000:
            self.preview_source = image.scaled(1000, 1000, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation)
        self.result_image = QImage(image)
        self.parameter_values = {}
        self.setWindowTitle(f"{mode_name} · 自动视觉设计")
        self.resize(1060, 780)
        self.setMinimumSize(760, 650)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(26, 24, 26, 22)
        layout.setSpacing(16)

        header = QHBoxLayout()
        self.back_button = QPushButton("返回主页面")
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.setEnabled(parent is not None)
        self.back_button.clicked.connect(self.return_home)
        header.addWidget(self.back_button)
        title = QLabel(mode_name)
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()
        self.preview = self.preview_class(self.preview_source)
        self.comparison = PreviewComparison(self, self.preview, self.preview_source)
        self.preview.comparison = self.comparison
        header.addWidget(self.comparison.hold_button)
        header.addWidget(self.comparison.split_button)
        header.addSpacing(8)
        export_button = QPushButton("导出图片")
        self.export_button = export_button
        export_button.setObjectName("primary")
        export_button.setCursor(Qt.CursorShape.PointingHandCursor)
        export_button.clicked.connect(self.export_image)
        header.addWidget(export_button)
        layout.addLayout(header)

        note = QLabel("界面预览：当前显示原图，参数暂不改变图片效果。")
        self.note = note
        note.setObjectName("muted")
        layout.addWidget(note)
        layout.addWidget(self.preview, 1)

        panel = QFrame()
        self.parameters_panel = panel
        panel.setObjectName("panel")
        parameters = QVBoxLayout(panel)
        parameters.setContentsMargins(18, 16, 18, 16)
        parameters.setSpacing(14)
        heading = QLabel("参数调整")
        heading.setObjectName("sectionTitle")
        parameters.addWidget(heading)
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(12)
        for index in range(PARAMETER_COUNTS[mode_index]):
            name = f"参数{index + 1}"
            self.parameter_values[name] = 50
            row = QHBoxLayout()
            row.addWidget(QLabel(name))
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, 100)
            slider.setValue(50)
            value_label = QLabel("50")
            value_label.setFixedWidth(30)
            value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            slider.setAccessibleName(name)
            slider.valueChanged.connect(
                lambda value, key=name, label=value_label: self.update_parameter(key, label, value)
            )
            row.addWidget(slider, 1)
            row.addWidget(value_label)
            grid.addLayout(row, index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        parameters.addLayout(grid)
        layout.addWidget(panel)
        self.statusBar().showMessage(f"{self.image_path.name}  ·  {image.width()} × {image.height()}")

    def return_home(self):
        if self._discard_confirmed or self._back_dialog is not None:
            return
        home = self.parentWidget()
        box = discard_dialog(
            self, "返回主页面" if home else "关闭编辑器", "是否放弃当前编辑效果？",
            "选择 Yes 将放弃当前编辑并返回主页面，已导入的照片仍会保留。"
            if home else "选择 Yes 将放弃当前编辑并关闭窗口。",
        )
        self._back_dialog = box
        self.back_button.setEnabled(False)

        def finish(answer):
            self._back_dialog = None
            self.back_button.setEnabled(home is not None)
            if answer != QMessageBox.StandardButton.Yes:
                return
            if home is not None:
                if home.isMinimized():
                    home.showNormal()
                else:
                    home.show()
                home.raise_()
                home.activateWindow()
            self.discard_and_close()

        box.finished.connect(finish)
        box.open()

    def discard_and_close(self):
        """单个窗口或主页已确认放弃，后台任务完成后重试关闭也无需再询问。"""
        if self._discard_confirmed:
            return
        self._discard_confirmed = True
        if self._back_dialog is not None:
            self._back_dialog.reject()
        if hasattr(self, "cancel_operation"):
            self.cancel_operation()
        self.close()

    def _prepare_close(self):
        """确认后才释放模式资源。若需异步等待，返回 False 并在完成后调用 close。"""
        return True

    def closeEvent(self, event):
        if not self._discard_confirmed:
            event.ignore()
            self.return_home()
            return
        if not self._prepare_close():
            event.ignore()
            return
        super().closeEvent(event)
        self.editingDiscarded.emit()

    def update_parameter(self, key, label, value):
        self.parameter_values[key] = value
        label.setText(str(value))

    def image_for_export(self):
        return self.result_image

    def export_default_path(self):
        folder = self.image_path.parent
        if not folder.is_dir() or not os.access(folder, os.W_OK):
            pictures = Path.home()/"Pictures"
            folder = pictures if pictures.is_dir() else Path.home()
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", self.image_path.stem).strip(" .")
        return folder/f"{(stem or 'image')[:60]}_export.png"

    def export_image(self):
        path, selected_filter = QFileDialog.getSaveFileName(
            self, "导出图片", str(self.export_default_path()),
            "PNG 图片 (*.png);;JPEG 图片 (*.jpg *.jpeg)",
        )
        if not path:
            return
        destination = Path(path)
        if not destination.suffix:
            destination = destination.with_suffix(".jpg" if "JPEG" in selected_filter else ".png")
        suffix = destination.suffix.lower()
        if suffix not in (".png", ".jpg", ".jpeg"):
            QMessageBox.warning(self, "无法导出", "请选择 PNG 或 JPEG 格式。")
            return
        try:
            image = self.image_for_export()
        except MemoryError:
            QMessageBox.warning(self, "导出失败", "内存不足，未能生成原尺寸图片。请释放内存后重试。")
            return
        except ValueError as error:
            QMessageBox.warning(self, "导出失败", str(error))
            return
        self.save_export_image(image,destination)

    def save_export_image(self,image,destination):
        suffix=destination.suffix.lower()
        if suffix in (".jpg", ".jpeg"):
            # JPEG 不支持透明度，以白色背景合成。
            original = image
            image = QImage(original.size(), QImage.Format.Format_RGB32)
            image.fill(Qt.GlobalColor.white)
            painter = QPainter(image)
            painter.drawImage(0, 0, original)
            painter.end()
        writer = QImageWriter(str(destination), b"png" if suffix == ".png" else b"jpeg")
        writer.setQuality(95)
        if not writer.write(image):
            QMessageBox.warning(self, "导出失败", writer.errorString())
            return False
        self.statusBar().showMessage(f"已导出：{destination}")
        return True
