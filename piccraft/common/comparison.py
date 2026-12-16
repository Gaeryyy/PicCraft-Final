"""编辑器的临时原图和分屏预览。对比只影响画布绘制，不替换渲染结果。"""

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QComboBox, QLineEdit, QPlainTextEdit,
    QPushButton, QTextEdit, QWidget,
)


class PreviewComparison(QObject):
    def __init__(self, editor, preview, original):
        super().__init__(editor)
        self.preview = preview
        self.original = original
        self.photo_rect = None  # 镂空拼接的照片在合成画布中的像素位置
        self.split_position = .5
        self._held = False
        self._cursor = None
        self._drag = None
        self._drag_image = None

        self.hold_button = QPushButton("按住看原图  ·  空格")
        self.hold_button.setToolTip("按住此按钮或空格键查看原图，松开恢复当前视图")
        self.hold_button.pressed.connect(lambda: self._hold(True))
        self.hold_button.released.connect(lambda: self._hold(False))
        self.split_button = QPushButton("分屏对比")
        self.split_button.setCheckable(True)
        self.split_button.setToolTip("左侧原图，右侧效果。拖动分割线，双击居中，Esc 退出对比")
        self.split_button.toggled.connect(self._view_changed)
        for button in (self.hold_button, self.split_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet("""
                QPushButton { padding: 9px 13px; text-align: center; }
                QPushButton:pressed, QPushButton:checked {
                    background: #e6efff; border: 1px solid #7899ce; color: #224d94;
                }
            """)
        editor.installEventFilter(self)
        preview.installEventFilter(self)

    @property
    def active(self):
        return self._held or self.split_button.isChecked()

    def _hold(self, held):
        if held != self._held:
            self._held = held
            self.hold_button.setDown(held)
            self._view_changed()

    def _view_changed(self):
        self._drag = self._drag_image = None
        if self.active:
            if self._cursor is None:
                self._cursor = self.preview.cursor()
            self.preview.setCursor(Qt.CursorShape.ArrowCursor if self._held
                                   else Qt.CursorShape.OpenHandCursor)
        elif self._cursor is not None:
            self.preview.setCursor(self._cursor)
            self._cursor = None
        self.preview.update()

    def eventFilter(self, watched, event):
        kind = event.type()
        if watched is self.parent():
            if kind == QEvent.Type.Show:
                # 在各模式完成界面构建后绑定，只处理本编辑窗口内的快捷键。
                for widget in watched.findChildren(QWidget):
                    if widget.focusPolicy() != Qt.FocusPolicy.NoFocus and widget.window() is watched:
                        widget.installEventFilter(self)
            elif kind in (QEvent.Type.WindowDeactivate, QEvent.Type.WindowBlocked, QEvent.Type.Hide):
                self._hold(False)
                if self._drag is not None:
                    self._view_changed()
        if kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.ShortcutOverride):
            return self._key_event(watched, event)
        if watched is self.preview and self.active:
            if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove,
                        QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick):
                return self._mouse_event(event)
        return False

    def _key_event(self, watched, event):
        key = event.key()
        kind = event.type()
        if key == Qt.Key.Key_Space and kind == QEvent.Type.KeyRelease and self._held:
            if not event.isAutoRepeat():
                self._hold(False)
            return True
        if isinstance(watched, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)):
            return False
        if isinstance(watched, QComboBox) and watched.isEditable():
            return False
        if event.modifiers() != Qt.KeyboardModifier.NoModifier or QApplication.activePopupWidget():
            return False
        if key == Qt.Key.Key_Space:
            if kind == QEvent.Type.ShortcutOverride:
                event.accept()
            elif kind == QEvent.Type.KeyPress and not event.isAutoRepeat():
                # 编辑工具拖动途中不能截走本应交给工具的鼠标释放事件。
                if not QApplication.mouseButtons() & Qt.MouseButton.LeftButton:
                    self._hold(True)
            return True
        if key == Qt.Key.Key_Escape and kind == QEvent.Type.KeyPress and self.split_button.isChecked():
            self.split_button.setChecked(False)
            return True
        return self.active and watched is self.preview and key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)

    def _target(self):
        if self.photo_rect is not None:
            return self.preview.to_widget_rect(self.photo_rect)
        return self.preview.image_rect()

    def visible_photo(self):
        return self._target().intersected(self.preview.viewport_rect())

    def _divider_x(self, area):
        return area.left() + area.width() * self.split_position

    def _mouse_event(self, event):
        if self._held:
            return True
        pos = event.position()
        area = self.visible_photo()
        near = (not area.isEmpty() and area.top() <= pos.y() <= area.bottom()
                and abs(pos.x() - self._divider_x(area)) <= 16)
        kind = event.type()
        if kind == QEvent.Type.MouseButtonDblClick and near and event.button() == Qt.MouseButton.LeftButton:
            self.split_position = .5
            self._view_changed()
        elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self.preview.setFocus()
            self._drag = "divider" if near else "pan"
            self._last = pos
            # 监控效果每次绘制都要合成，拖动时复用这一帧，松开后显示最新结果。
            self._drag_image = self.preview.effect_image()
        elif kind == QEvent.Type.MouseMove and self._drag is None:
            self.preview.setCursor(Qt.CursorShape.SizeHorCursor if near else Qt.CursorShape.OpenHandCursor)
        if self._drag == "divider" and area.width() > 0:
            self.split_position = min(1., max(0., (pos.x() - area.left()) / area.width()))
            self.preview.setCursor(Qt.CursorShape.SizeHorCursor)
        elif self._drag == "pan":
            self.preview.pan += pos - self._last
            self._last = pos
            self.preview.setCursor(Qt.CursorShape.ClosedHandCursor)
        if kind == QEvent.Type.MouseButtonRelease:
            self._view_changed()
        elif self._drag:
            self.preview.update()
        return True

    def paint(self, painter):
        target = self._target()
        area = self.visible_photo()
        if self._held:
            painter.drawImage(target, self.original)
            self._label(painter, area, "原图")
            return
        effect = self._drag_image if self._drag_image is not None else self.preview.effect_image()
        painter.drawImage(self.preview.image_rect(), effect)
        if area.isEmpty():
            return
        x = self._divider_x(area)
        left = QRectF(area)
        left.setRight(x)
        right = QRectF(area)
        right.setLeft(x)
        # 先清空原图一侧，避免透明像素透出底下的效果。拼接色块保留在照片外。
        painter.save()
        painter.setClipRect(left)
        painter.fillRect(left, QColor("#eef0f3"))
        painter.drawImage(target, self.original)
        painter.restore()
        self._label(painter, left, "原图")
        self._label(painter, right, "效果", align_right=True)
        self._handle(painter, area, x)

    @staticmethod
    def _label(painter, area, text, align_right=False):
        if area.width() < 82 or area.height() < 48:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = painter.font()
        font.setPixelSize(12)
        font.setBold(True)
        painter.setFont(font)
        box = QRectF(area.right() - 58 if align_right else area.left() + 10, area.top() + 10, 48, 24)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(19, 30, 48, 185))
        painter.drawRoundedRect(box, 6, 6)
        painter.setPen(Qt.GlobalColor.white)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    @staticmethod
    def _handle(painter, area, x):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for color, width in ((QColor(0, 0, 0, 90), 4), (Qt.GlobalColor.white, 2)):
            painter.setPen(QPen(color, width))
            painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
        painter.translate(x, area.center().y())
        painter.setPen(QPen(QColor(0, 0, 0, 75), 1))
        painter.setBrush(Qt.GlobalColor.white)
        painter.drawEllipse(QPointF(), 15, 15)
        painter.setPen(QPen(QColor("#294d84"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for side in (-1, 1):
            for y in (-4, 4):
                painter.drawLine(QPointF(side * 4, y), QPointF(side * 8, 0))
