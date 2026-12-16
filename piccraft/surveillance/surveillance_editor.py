"""数码监控模式的独立编辑器，支持创建和编辑监控框。"""

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QSizeF, Signal, QThread, QTimer, Slot
from PySide6.QtGui import QColor, QFont, QImage, QPen
from PySide6.QtWidgets import (QColorDialog, QComboBox, QFontComboBox, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSlider,
    QSpinBox, QCheckBox, QWidget, QVBoxLayout, QGroupBox, QToolButton, QLayout, QDialog)

from piccraft.common.editor import EditorWindow, ImagePreview
from piccraft.surveillance.surveillance import (
    MonitorBox, magnifier_placements, magnifier_size, render_surveillance,
)
from piccraft.surveillance.surveillance_invert import BACKGROUND_COLORS, SYMBOL_STYLES, adapted_tint, has_subject


class FaceDetectionWorker(QThread):
    detected = Signal(object)
    failed = Signal(str)

    def __init__(self, image, parent=None):
        super().__init__(parent)
        self.image = image.copy()

    def run(self):
        try:
            from piccraft.surveillance.surveillance_detection import detect_faces
            self.detected.emit(detect_faces(self.image))
        except Exception as error:
            self.failed.emit(str(error))


class SubjectMaskWorker(QThread):
    """在后台用 MobileSAM 从多个框提示提取主体，避免阻塞界面。"""

    extracted = Signal(object)
    failed = Signal(str)

    def __init__(self, image, boxes, parent=None):
        super().__init__(parent)
        self.image = image.copy()
        self.boxes = list(boxes)

    def run(self):
        try:
            from piccraft.surveillance.subject_segmentation import extract_subject_masks
            self.extracted.emit(extract_subject_masks(self.image, self.boxes))
        except Exception as error:
            self.failed.emit(str(error))


class MonitorPreview(ImagePreview):
    boxesChanged = Signal()
    subjectChanged = Signal()

    def __init__(self, image, parent=None):
        super().__init__(image, parent)
        self.boxes = []
        self.selected_id = None
        self.box_color = QColor("#ff3030")
        self.line_width = 2.0
        self.edit_mode = "select"
        # 反选主体框独立于监控框：可连续框选多个，只用于提取主体，不参与监控框的选中与编辑。
        self.subject_rects = []
        self.subject_mode = False
        self.subject_color = QColor("#00e0ff")
        self._drag_kind = self._drag_box = self._drag_start = None
        self._drag_original = None
        self._zoom_offset = None
        self._zoom_area = None
        self._handle_size = 9
        self.settings = {}

    def image_rect_to_norm(self, rect):
        return QRectF(rect.x()/self.image.width(), rect.y()/self.image.height(),
                      rect.width()/self.image.width(), rect.height()/self.image.height())

    def box_rect_image(self, box):
        return QRectF(box.x*self.image.width(), box.y*self.image.height(),
                      box.width*self.image.width(), box.height*self.image.height())

    def subject_rects_image(self):
        return [QRectF(rect.x()*self.image.width(), rect.y()*self.image.height(),
                       rect.width()*self.image.width(), rect.height()*self.image.height())
                for rect in self.subject_rects]

    def begin_subject(self):
        """进入独立主体框的绘制模式，期间不响应监控框的选择、拖动和添加。"""
        self.subject_mode = True
        self.edit_mode = "select"
        self.selected_id = None
        self._rubber = None
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.update()

    def box_at(self, point):
        return next((box for box in reversed(self.boxes) if self.box_rect_image(box).contains(point)), None)

    def magnifier_at(self, point, widget_point=None):
        for box, area in magnifier_placements(self.image.width(), self.image.height(),
                                              self.boxes, self.settings):
            # 细长小图的右下角手柄可能部分位于图外。
            if area.contains(point) or (widget_point is not None and self.magnifier_handle_at(area, widget_point)):
                return box, area
        return None

    def handle_at(self, box, widget_point):
        rect = self.to_widget_rect(self.box_rect_image(box))
        for name, point in (("nw", rect.topLeft()), ("ne", rect.topRight()),
                            ("sw", rect.bottomLeft()), ("se", rect.bottomRight())):
            if QRectF(point-QPointF(7, 7), QSizeF(14, 14)).contains(widget_point):
                return name
        return None

    def magnifier_handle_at(self, area, widget_point):
        rect = self.to_widget_rect(area)
        # 横、竖长条都按长边限制手柄热区，留出中心区域用于移动。
        size = min(14., max(rect.width(), rect.height())*.30)
        return QRectF(rect.bottomRight()-QPointF(size, size), QSizeF(size+4, size+4)).contains(widget_point)

    def effect_image(self):
        return render_surveillance(self.image, self.boxes, self.settings)

    def paint_overlays(self, painter):
        for box in self.boxes:
            rect = self.to_widget_rect(self.box_rect_image(box))
            selected = box.id == self.selected_id
            if selected:
                painter.setPen(QPen(Qt.GlobalColor.white, 1)); painter.setBrush(self.box_color)
                for point in (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()):
                    painter.drawRect(QRectF(point-QPointF(4, 4), QSizeF(8, 8)))
        for box, area in magnifier_placements(self.image.width(), self.image.height(),
                                              self.boxes, self.settings):
            corner = self.to_widget_rect(area).bottomRight()
            painter.setPen(QPen(Qt.GlobalColor.white, 1)); painter.setBrush(self.box_color)
            painter.drawRect(QRectF(corner-QPointF(4, 4), QSizeF(8, 8)))
        if self._rubber and self.subject_mode:
            rect = self.to_widget_rect(self._rubber)
            painter.fillRect(rect, QColor(0, 224, 255, 40))
            painter.setPen(QPen(self.subject_color, 1.5, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush); painter.drawRect(rect)
        font = QFont(); font.setBold(True); font.setPixelSize(12)
        painter.setFont(font)
        for index, subject in enumerate(self.subject_rects_image()):
            rect = self.to_widget_rect(subject)
            painter.setPen(QPen(self.subject_color, 2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush); painter.drawRect(rect)
            title = f"主体 {index+1}"
            width = painter.fontMetrics().horizontalAdvance(title)+10
            height = painter.fontMetrics().height()+2
            tag = QRectF(rect.left()+2, rect.top()+2, width, height)
            painter.fillRect(tag, QColor(0, 40, 52, 190))
            painter.setPen(self.subject_color)
            painter.drawText(tag, Qt.AlignmentFlag.AlignCenter, title)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        pos = event.position()
        if not self.viewport_rect().contains(pos) or not self.image_rect().contains(pos):
            return
        self.setFocus(); self._last_widget = pos
        point = self.to_image(pos)
        if self.subject_mode:
            self._drag_kind = "subject_add"; self._drag_start = point
            self._rubber = QRectF(point, point); self.update(); return
        if self.edit_mode == "add":
            self._drag_kind = "add"; self._drag_start = point
            self._rubber = QRectF(point, point); self.update(); return
        box = next((b for b in self.boxes if b.id == self.selected_id), None)
        handle = self.handle_at(box, pos) if box else None
        if handle:
            self._drag_kind, self._drag_box = "resize:"+handle, box
        else:
            hit = self.magnifier_at(point, pos)
            if hit:
                self.selected_id, self._drag_box = hit[0].id, hit[0]
                self._drag_start = point
                self._zoom_area = QRectF(hit[1])
                if self.magnifier_handle_at(hit[1], pos):
                    self._drag_kind = "zoom_resize"
                else:
                    self._drag_kind = "zoom"; self._zoom_offset = point-hit[1].topLeft()
                self.update(); return
            box = self.box_at(point)
            if box:
                self.selected_id = box.id; self._drag_kind = "move"; self._drag_box = box
            else:
                self.selected_id = None; self._drag_kind = "pan"
        self._drag_start = point
        self._drag_original = QRectF(self.box_rect_image(box)) if box else None
        self.update()

    def mouseMoveEvent(self, event):
        if not self._drag_kind:
            return super().mouseMoveEvent(event)
        point = self.to_image(event.position())
        bounds = QRectF(0, 0, self.image.width(), self.image.height())
        if self._drag_kind == "pan":
            self.pan += event.position()-self._last_widget; self._last_widget = event.position()
        elif self._drag_kind == "subject_add":
            self._rubber = QRectF(self._drag_start, point).normalized().intersected(bounds)
        elif self._drag_kind == "add":
            self._rubber = QRectF(self._drag_start, point).normalized().intersected(bounds)
        elif self._drag_kind == "move":
            moved = self._drag_original.translated(point.x()-self._drag_start.x(), point.y()-self._drag_start.y()).intersected(bounds)
            self._store_rect(self._drag_box, moved)
        elif self._drag_kind in ("zoom", "zoom_resize"):
            area = self._zoom_area
            short = min(self.image.width(), self.image.height())
            if self._drag_kind == "zoom_resize":
                # 只采用鼠标位移在原对角线上的分量，按下手柄时不跳变。
                diagonal = area.bottomRight() - area.topLeft()
                movement = QPointF.dotProduct(point - self._drag_start, diagonal)
                factor = 1 + movement / QPointF.dotProduct(diagonal, diagonal)
                length = max(area.width(), area.height()) * factor
                size = magnifier_size(area, short, length/short)
                target = area.topLeft()
                self._drag_box.zoom_size = max(size.width(), size.height()) / short
            else:
                target = point-self._zoom_offset
                size = area.size()
                # 自动避让曾缩小小图时，固定位置也保留当前可见尺寸。
                original = self.box_rect_image(self._drag_box)
                if size != magnifier_size(original, short, self._drag_box.zoom_size):
                    self._drag_box.zoom_size = max(size.width(), size.height()) / short
            left = min(max(0.0, target.x()), self.image.width()-size.width())
            top = min(max(0.0, target.y()), self.image.height()-size.height())
            self._drag_box.zoom_x = left/self.image.width()
            self._drag_box.zoom_y = top/self.image.height()
        elif self._drag_kind.startswith("resize:"):
            direction = self._drag_kind.split(":", 1)[1]
            r = QRectF(self._drag_original)
            if "w" in direction: r.setLeft(point.x())
            if "e" in direction: r.setRight(point.x())
            if "n" in direction: r.setTop(point.y())
            if "s" in direction: r.setBottom(point.y())
            r = r.normalized().intersected(bounds)
            if r.width() >= 4 and r.height() >= 4: self._store_rect(self._drag_box, r)
        self.update()

    def _store_rect(self, box, rect):
        n = self.image_rect_to_norm(rect)
        box.x, box.y, box.width, box.height = n.x(), n.y(), n.width(), n.height()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self._drag_kind:
            return super().mouseReleaseEvent(event)
        subject_done = self._drag_kind == "subject_add"
        subject_updated = False
        if subject_done:
            if self._rubber and self._rubber.width() >= 4 and self._rubber.height() >= 4:
                self.subject_rects.append(self.image_rect_to_norm(self._rubber))
                subject_updated = True
        elif self._drag_kind == "add" and self._rubber and self._rubber.width() >= 4 and self._rubber.height() >= 4:
            n = self.image_rect_to_norm(self._rubber)
            box = MonitorBox(n.x(), n.y(), n.width(), n.height())
            self.boxes.append(box); self.selected_id = box.id; self.edit_mode = "select"
        self._drag_kind = self._drag_box = self._drag_start = self._drag_original = self._rubber = None
        self._zoom_offset = self._zoom_area = None
        self.setCursor(Qt.CursorShape.CrossCursor if self.subject_mode
                       else Qt.CursorShape.OpenHandCursor); self.update()
        if subject_updated:
            self.subjectChanged.emit()
        elif not subject_done:
            self.boxesChanged.emit()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selected(); event.accept(); return
        if event.key() == Qt.Key.Key_Escape:
            if self.subject_mode:
                self.subject_mode = False; self._rubber = None
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.edit_mode = "select"
        super().keyPressEvent(event)

    def delete_selected(self):
        self.boxes[:] = [box for box in self.boxes if box.id != self.selected_id]
        self.selected_id = None; self.update(); self.boxesChanged.emit()


class SurveillanceEditor(EditorWindow):
    preview_class = MonitorPreview
    upscale_preview = True

    def __init__(self, image, image_path, mode_index, mode_name, parent=None):
        super().__init__(image, image_path, mode_index, mode_name, parent)
        self.source_image = image.copy()
        self.monitor_preview = self.preview
        self.settings = {"layout": "监控取景器", "tone": "冷色", "color": "#ff3030",
                         "line": 2, "scan": 18, "camera": "CAMERA 0.2",
                         "timestamp": "23:12:07", "magnifier": True, "warning": True,
                         "font": "Consolas", "font_size": 9,
                         "invert": False, "subject_mask": None, "symbols": "方块",
                         "block": 16, "gap": 15, "bg_blur": 65, "bg_color": "原色",
                         "bg_mask": False, "bg_tint": None, "seed": 7,
                         "bg_grain": True, "subject_base": True, "subject_base_color": "#f4f2ed"}
        self.monitor_preview.settings = self.settings
        layout = self.centralWidget().layout()
        self.note.setText("手动添加框；点击选择，拖框移动，拖四角缩放；拖放大图移动、拖其右下角改大小；Delete 删除。"
                          "符号化的主体用“框选主体”单独选取，与监控框互不影响。")
        self.note.setWordWrap(True)
        self._detection_worker = None
        self._subject_worker = None
        self._subject_request = None
        self._automatic_subject_mask = None
        self._mask_dialog = None
        self._close_pending = False
        self._build_controls(layout)
        self.monitor_preview.boxesChanged.connect(self.sync_box_list)
        self.monitor_preview.subjectChanged.connect(self.subject_box_changed)
        self.sync_box_list()

    def _build_controls(self, layout):
        layout.removeWidget(self.parameters_panel);self.parameters_panel.hide();self.parameters_panel.deleteLater()
        panel=QFrame();panel.setObjectName("panel")
        root=QVBoxLayout(panel);root.setContentsMargins(18,14,18,14);root.setSpacing(18)
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.parameter_sections=[]

        def section(title):
            box=QGroupBox(title);grid=QGridLayout(box)
            grid.setContentsMargins(14,20,14,14);grid.setHorizontalSpacing(14);grid.setVerticalSpacing(12)
            grid.setColumnStretch(1,1);grid.setColumnStretch(2,1)
            root.addWidget(box);self.parameter_sections.append(box)
            return grid

        def hint(text):
            label=QLabel(text);label.setWordWrap(True);label.setObjectName("muted");return label

        def slider_row(grid,title,row,slider,suffix=""):
            grid.addWidget(QLabel(title),row,0);grid.addWidget(slider,row,1,1,2)
            number=QLabel(f"{slider.value()}{suffix}");number.setMinimumWidth(55)
            slider.setAccessibleName(title)
            slider.valueChanged.connect(lambda value:number.setText(f"{value}{suffix}"))
            grid.addWidget(number,row,3)
            return number

        # 1. 先建立监控框，再明确选中对象。
        grid=section("1 · 监控框")
        self.detect_button=QPushButton("自动识别人脸")
        self.detect_button.setToolTip("YuNet 深度模型在本机 CPU 离线检测；再次检测会替换旧的人脸框，保留手动框。")
        self.detect_button.clicked.connect(self.detect_faces)
        self.add_button=QPushButton("手动添加框");self.add_button.clicked.connect(self.begin_add)
        grid.addWidget(self.detect_button,0,0,1,2);grid.addWidget(self.add_button,0,2,1,2)
        self.box_list=QComboBox();self.box_list.setPlaceholderText("暂无监控框")
        self.box_list.currentIndexChanged.connect(self.select_box)
        self.delete_button=QPushButton("删除当前框")
        self.delete_button.clicked.connect(self.monitor_preview.delete_selected)
        grid.addWidget(QLabel("当前监控框"),1,0);grid.addWidget(self.box_list,1,1,1,2)
        grid.addWidget(self.delete_button,1,3)
        self.selection_hint=hint("先添加或选择一个监控框；也可在预览中点击选框。")
        grid.addWidget(self.selection_hint,2,0,1,4)

        # 2. 当前框的标签与应用于全部框的样式分开说明。
        grid=section("2 · 标签与框样式")
        self.label_edit=QPlainTextEdit();self.label_edit.setFixedHeight(76)
        self.label_edit.setPlaceholderText("先添加或选择一个监控框")
        self.label_edit.textChanged.connect(self.set_label)
        grid.addWidget(QLabel("当前框标签"),0,0);grid.addWidget(self.label_edit,0,1,1,3)
        grid.addWidget(hint("最多 4 行，留空即可隐藏文字；标签只修改当前框。"),1,1,1,3)
        grid.addWidget(hint("以下框色、线宽、字体和字号应用于全部监控框。"),2,0,1,4)
        color_holder=QWidget();color_row=QHBoxLayout(color_holder);color_row.setContentsMargins(0,0,0,0)
        self.color_swatch=QLabel();self.color_swatch.setFixedSize(28,24)
        self.color_code=QLabel();self.color_code.setObjectName("muted")
        color_row.addWidget(self.color_swatch);color_row.addWidget(self.color_code)
        self.quick_color_buttons={}
        for title,value in (("红","#ff2020"),("绿","#19e63c"),("蓝","#2f6bff")):
            button=QPushButton(title);button.setToolTip(f"全部监控框使用 {value}")
            button.setStyleSheet("QPushButton{background:%s;color:white;border:1px solid #aaa;border-radius:4px;padding:4px 12px;}"%value)
            button.clicked.connect(lambda checked=False,color=value:self.use_color(QColor(color)))
            color_row.addWidget(button);self.quick_color_buttons[title]=button
        self.color_button=QPushButton("自选颜色…");self.color_button.clicked.connect(self.choose_color)
        color_row.addWidget(self.color_button);color_row.addStretch()
        grid.addWidget(QLabel("框颜色"),3,0);grid.addWidget(color_holder,3,1,1,3)
        self.width_slider=QSlider(Qt.Orientation.Horizontal);self.width_slider.setRange(1,8);self.width_slider.setValue(2)
        self.width_slider.setPageStep(1);self.width_slider.valueChanged.connect(self.set_line_width)
        slider_row(grid,"框线粗细",4,self.width_slider)
        self.font_combo=QFontComboBox();self.font_combo.setCurrentFont(QFont("Consolas"))
        self.font_combo.currentFontChanged.connect(lambda font:self.set_setting("font",font.family()))
        self.size_spin=QSpinBox();self.size_spin.setRange(6,24);self.size_spin.setValue(9);self.size_spin.setSuffix(" pt")
        self.size_spin.valueChanged.connect(lambda value:self.set_setting("font_size",value))
        grid.addWidget(QLabel("标签字体"),5,0);grid.addWidget(self.font_combo,5,1,1,3)
        grid.addWidget(QLabel("标签字号"),6,0);grid.addWidget(self.size_spin,6,1,1,3)

        # 3. 整体照片的效果与监控信息。
        grid=section("3 · 整体画面")
        self.layout_combo=QComboBox();self.layout_combo.addItems(["监控取景器","监控档案 / 拼贴"])
        self.layout_combo.currentTextChanged.connect(lambda value:self.set_setting("layout",value))
        self.tone_combo=QComboBox();self.tone_combo.addItems(["冷色","原色","黑白"])
        self.tone_combo.currentTextChanged.connect(lambda value:self.set_setting("tone",value))
        grid.addWidget(QLabel("版式"),0,0);grid.addWidget(self.layout_combo,0,1,1,3)
        grid.addWidget(QLabel("画面色调"),1,0);grid.addWidget(self.tone_combo,1,1,1,3)
        self.scan_slider=QSlider(Qt.Orientation.Horizontal);self.scan_slider.setRange(0,40);self.scan_slider.setValue(18)
        self.scan_slider.valueChanged.connect(lambda value:self.set_setting("scan",value))
        slider_row(grid,"扫描线强度",2,self.scan_slider)
        self.camera_edit=QLineEdit(self.settings["camera"]);self.camera_edit.setPlaceholderText("摄像头编号")
        self.camera_edit.editingFinished.connect(lambda:self.set_setting("camera",self.camera_edit.text()))
        self.time_edit=QLineEdit(self.settings["timestamp"]);self.time_edit.setPlaceholderText("时间码")
        self.time_edit.editingFinished.connect(lambda:self.set_setting("timestamp",self.time_edit.text()))
        grid.addWidget(QLabel("摄像头编号"),3,0);grid.addWidget(self.camera_edit,3,1,1,3)
        grid.addWidget(QLabel("时间码"),4,0);grid.addWidget(self.time_edit,4,1,1,3)

        # 4. 可折叠的装饰选项；关闭放大后不显示相关操作。
        self.decoration_toggle=QToolButton();self.decoration_toggle.setText("4 · 放大与装饰")
        self.decoration_toggle.setCheckable(True);self.decoration_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.decoration_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        root.addWidget(self.decoration_toggle)
        self.decoration_content=QWidget();deco=QVBoxLayout(self.decoration_content)
        deco.setContentsMargins(14,0,14,8);deco.setSpacing(12);deco.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.magnifier_check=QCheckBox("显示局部放大框");self.magnifier_check.setChecked(True)
        self.magnifier_check.toggled.connect(lambda value:self.set_setting("magnifier",value))
        deco.addWidget(self.magnifier_check)
        self.magnifier_controls=QWidget();zoom=QGridLayout(self.magnifier_controls);zoom.setContentsMargins(0,0,0,0)
        self.magnifier_target=QComboBox()
        self.magnifier_target.setPlaceholderText("请先添加监控框")
        self.magnifier_target.currentIndexChanged.connect(self.box_list.setCurrentIndex)
        zoom.addWidget(QLabel("调整对象"),0,0)
        zoom.addWidget(self.magnifier_target,0,1,1,3)
        self.magnifier_slider=QSlider(Qt.Orientation.Horizontal);self.magnifier_slider.setRange(4,90);self.magnifier_slider.setValue(20)
        self.magnifier_slider.setMinimumHeight(26)
        self.magnifier_slider.setToolTip("放大图保持监控框的宽高比，百分比表示放大图长边占照片短边的比例。")
        self.magnifier_slider.valueChanged.connect(self.set_magnifier_size)
        self.magnifier_value=slider_row(zoom,"放大框尺寸",1,self.magnifier_slider,"%")
        self.reset_zoom_button=QPushButton("重置所有放大框位置");self.reset_zoom_button.clicked.connect(self.reset_magnifiers)
        self.reset_zoom_button.setToolTip("恢复全部放大框的自动排布，并恢复默认大小。")
        zoom.addWidget(self.reset_zoom_button,2,0,1,4)
        self.magnifier_hint=hint("")
        zoom.addWidget(self.magnifier_hint,3,0,1,4)
        deco.addWidget(self.magnifier_controls)
        self.warning_check=QCheckBox("显示警告标记");self.warning_check.setChecked(True)
        self.warning_check.toggled.connect(lambda value:self.set_setting("warning",value));deco.addWidget(self.warning_check)
        root.addWidget(self.decoration_content);self.decoration_content.hide()
        self.decoration_toggle.toggled.connect(self.toggle_decorations)

        # 5. 主体符号化独立于监控框，用开关展开完整流程。
        grid=section("5 · 主体符号化")
        self.invert_check=QCheckBox("启用主体符号化")
        self.invert_check.setToolTip("用符号重绘主体并调整背景；符号颜色跟随全部监控框的颜色。")
        self.invert_check.toggled.connect(self.toggle_invert);grid.addWidget(self.invert_check,0,0,1,4)
        self.subject_content=QWidget();subject_root=QVBoxLayout(self.subject_content)
        subject_root.setContentsMargins(0,0,0,0);subject_root.setSpacing(14)
        subject_root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        subject_root.addWidget(hint("MobileSAM 本地模型：可框选人脸、人体或任意物体。框选主体 → 提取主体 → 涂抹修正；主体框与监控框独立。"))
        actions=QHBoxLayout()
        self.subject_button=QPushButton("框选主体");self.subject_button.clicked.connect(self.begin_subject)
        self.clear_subject_button=QPushButton("清除主体框");self.clear_subject_button.clicked.connect(self.clear_subject)
        self.extract_button=QPushButton("提取主体");self.extract_button.clicked.connect(self.extract_subject)
        actions.addWidget(self.subject_button);actions.addWidget(self.clear_subject_button);actions.addWidget(self.extract_button)
        subject_root.addLayout(actions)
        self.refine_button=QPushButton("涂抹修正主体…")
        self.refine_button.setToolTip("补回漏选部分、擦除误选背景；也可从空选区开始手动画主体。")
        self.refine_button.clicked.connect(self.refine_subject)
        subject_root.addWidget(self.refine_button)
        self.subject_status=hint("尚未框选主体：点“框选主体”框住主体，再提取。")
        subject_root.addWidget(self.subject_status)
        symbol_group=QGroupBox("主体符号");symbols=QGridLayout(symbol_group);symbols.setContentsMargins(12,20,12,12)
        self.symbol_combo=QComboBox();self.symbol_combo.addItems(list(SYMBOL_STYLES))
        self.symbol_combo.currentTextChanged.connect(lambda value:self.set_setting("symbols",value))
        symbols.addWidget(QLabel("符号类型"),0,0);symbols.addWidget(self.symbol_combo,0,1,1,3)
        self.block_slider=QSlider(Qt.Orientation.Horizontal);self.block_slider.setRange(8,50);self.block_slider.setValue(16)
        self.block_slider.setToolTip("数值越大，符号块越大、数量越少。")
        self.block_slider.valueChanged.connect(lambda value:self.set_setting("block",value))
        slider_row(symbols,"符号块大小",1,self.block_slider)
        self.gap_slider=QSlider(Qt.Orientation.Horizontal);self.gap_slider.setRange(0,60);self.gap_slider.setValue(15)
        self.gap_slider.valueChanged.connect(lambda value:self.set_setting("gap",value))
        slider_row(symbols,"符号留空比例",2,self.gap_slider,"%")
        self.subject_base_check=QCheckBox("显示主体浅色底");self.subject_base_check.setChecked(True)
        self.subject_base_check.setToolTip("关闭浅色底后，符号之间会透出清晰的主体。")
        self.subject_base_check.toggled.connect(lambda value:self.set_setting("subject_base",value))
        symbols.addWidget(self.subject_base_check,3,0,1,4)
        symbols.addWidget(hint("符号颜色跟随上方框颜色。"),4,0,1,4)
        subject_root.addWidget(symbol_group)
        background_group=QGroupBox("背景效果");background=QGridLayout(background_group)
        background.setContentsMargins(12,20,12,12)
        self.bg_color_combo=QComboBox();self.bg_color_combo.addItems(list(BACKGROUND_COLORS))
        self.bg_color_combo.currentTextChanged.connect(self.set_background_color)
        background.addWidget(QLabel("背景色彩"),0,0);background.addWidget(self.bg_color_combo,0,1,1,3)
        self.bg_blur_slider=QSlider(Qt.Orientation.Horizontal);self.bg_blur_slider.setRange(0,100);self.bg_blur_slider.setValue(65)
        self.bg_blur_slider.setToolTip("可预先设定强度，提取主体或应用涂抹选区后才会模糊背景。")
        self.bg_blur_slider.valueChanged.connect(lambda value:self.set_setting("bg_blur",value))
        slider_row(background,"背景模糊",1,self.bg_blur_slider)
        self.bg_grain_check=QCheckBox("背景颗粒");self.bg_grain_check.setChecked(True)
        self.bg_grain_check.toggled.connect(lambda value:self.set_setting("bg_grain",value))
        self.bg_mask_check=QCheckBox("压暗背景");self.bg_mask_check.toggled.connect(lambda value:self.set_setting("bg_mask",value))
        background.addWidget(self.bg_grain_check,2,0,1,4);background.addWidget(self.bg_mask_check,3,0,1,4)
        subject_root.addWidget(background_group)
        grid.addWidget(self.subject_content,1,0,1,4)
        self.subject_content.hide()
        root.addStretch()
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(240);scroll.setMaximumHeight(330);scroll.setWidget(panel)
        self.parameters_scroll=scroll;self.parameters_panel=panel;layout.addWidget(scroll)
        for widget in [panel]+panel.findChildren(QWidget):widget.installEventFilter(self)
        for combo in panel.findChildren(QComboBox):
            for widget in (combo.view(),combo.view().viewport(),combo.view().window()):widget.installEventFilter(self)

    def update_panel_state(self):
        box=self.selected_box()
        count=len(self.monitor_preview.boxes)
        self.box_list.setPlaceholderText("暂无监控框" if not count else "请选择监控框")
        self.box_list.setEnabled(bool(count))
        self.delete_button.setEnabled(box is not None)
        self.label_edit.setEnabled(box is not None)
        self.label_edit.setPlaceholderText("最多 4 行，留空隐藏文字" if box else "先添加或选择一个监控框")
        self.selection_hint.setText(f"共 {count} 个监控框；标签只修改当前框，可拖动框内移动、拖四角缩放。" if box
                                    else "先添加或选择一个监控框；也可在预览中点击选框。")
        magnifier=bool(self.settings["magnifier"])
        self.magnifier_controls.setVisible(magnifier)
        self.magnifier_target.setEnabled(magnifier and bool(count))
        self.magnifier_slider.setEnabled(magnifier and bool(count))
        self.reset_zoom_button.setEnabled(magnifier and bool(count))
        color=self.settings["color"]
        self.color_code.setText(color)
        self.color_swatch.setStyleSheet(f"background:{color};border:1px solid #b8bec8;border-radius:3px;")
        enabled=bool(self.settings["invert"])
        self.subject_content.setVisible(enabled)
        for widget in (self.symbol_combo,self.block_slider,self.gap_slider,self.bg_color_combo,
                       self.bg_blur_slider,self.bg_mask_check,self.bg_grain_check,self.subject_base_check):
            widget.setEnabled(enabled)
        subjects=bool(self.monitor_preview.subject_rects)
        busy=bool(self._subject_worker and self._subject_worker.isRunning())
        self.clear_subject_button.setEnabled(subjects or self.settings["subject_mask"] is not None)
        self.extract_button.setEnabled(enabled and subjects and not busy)
        self.refine_button.setEnabled(enabled and not busy)

    def toggle_decorations(self,expanded):
        self.decoration_content.setVisible(expanded)
        self.decoration_toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.parameters_panel.layout().activate();self.parameters_panel.updateGeometry()

    def begin_add(self):
        self.comparison.split_button.setChecked(False)
        self.monitor_preview.subject_mode = False
        self.monitor_preview.edit_mode = "add"; self.monitor_preview.setCursor(Qt.CursorShape.CrossCursor)
        self.note.setText("在照片上拖出矩形添加监控框；按 Esc 取消。")

    def detect_faces(self):
        if self._detection_worker and self._detection_worker.isRunning():
            return
        self.detect_button.setEnabled(False)
        self.detect_button.setText("正在检测…")
        self.note.setText("正在本机运行离线人脸检测；可继续查看照片，稍后会载入结果。")
        worker = FaceDetectionWorker(self.source_image, self)
        self._detection_worker = worker
        worker.detected.connect(self._faces_detected)
        worker.failed.connect(self._detection_failed)
        worker.finished.connect(self._detection_finished)
        worker.start()

    @Slot(object)
    def _faces_detected(self, faces):
        self.monitor_preview.boxes[:] = [box for box in self.monitor_preview.boxes if box.source != "face"]
        for x, y, width, height in faces:
            self.monitor_preview.boxes.append(MonitorBox(x, y, width, height,
                                                        label="FACE", source="face"))
        self.monitor_preview.selected_id = self.monitor_preview.boxes[-1].id if faces else None
        self.monitor_preview.update()
        self.sync_box_list()
        self.statusBar().showMessage(f"人脸检测完成：找到 {len(faces)} 个；检测框可继续手动编辑。")
        if not faces:
            self.note.setText("未检测到人脸。可以调整照片或继续使用“手动添加框”。")

    @Slot(str)
    def _detection_failed(self, message):
        self.note.setText(f"人脸检测不可用：{message}。仍可使用手动框选。")
        self.statusBar().showMessage("离线人脸检测失败，手动框选仍可用。")

    @Slot()
    def _detection_finished(self):
        self.detect_button.setEnabled(True)
        self.detect_button.setText("自动识别人脸")
        self._detection_worker = None

    def choose_color(self):
        color = QColorDialog.getColor(self.monitor_preview.box_color, self, "监控框颜色")
        if color.isValid():
            self.use_color(color)

    def use_color(self, color):
        self.monitor_preview.box_color = color
        self.settings["color"] = color.name()
        self.update_panel_state()
        self.monitor_preview.update()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Wheel and hasattr(self, "parameters_scroll"):
            # 展开的下拉列表自行处理滚轮，其余参数区滚轮统一转交面板。
            if isinstance(watched, QWidget):
                for combo in self.parameters_scroll.findChildren(QComboBox):
                    view = combo.view()
                    if view.isVisible() and (watched is view or view.isAncestorOf(watched)
                                             or watched.window() is view.window()):
                        self.scroll_wheel(view.verticalScrollBar(), event)
                        return True
            self.scroll_wheel(self.parameters_scroll.verticalScrollBar(), event)
            return True
        return super().eventFilter(watched, event)

    @staticmethod
    def scroll_wheel(bar, event):
        delta = event.pixelDelta().y()
        if not delta:
            delta = event.angleDelta().y()/120 * bar.singleStep()*3
        bar.setValue(round(bar.value()-delta))
        event.accept()

    def set_line_width(self, value):
        self.monitor_preview.line_width = value; self.settings["line"] = value; self.monitor_preview.update()

    def set_setting(self, key, value):
        self.settings[key] = value
        if key in ("magnifier","layout"):
            self.sync_box_list()
        self.monitor_preview.update()

    def toggle_invert(self, value):
        self.settings["invert"] = value
        if not value and self.monitor_preview.subject_mode:
            self.monitor_preview.subject_mode=False
            self.monitor_preview._rubber=None
            self.monitor_preview.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update_panel_state()
        self.parameters_panel.layout().activate();self.parameters_panel.updateGeometry()
        self.monitor_preview.update()
        if value and not has_subject(self.settings.get("subject_mask")):
            self.note.setText("先框选并提取主体，或用“涂抹修正主体”手动选取。选好主体后才会模糊背景。")
        elif value:
            self.note.setText("主体符号化已开启：符号颜色跟随框颜色；可调留空比例及背景效果。")
        else:
            self.note.setText("主体符号化已关闭，恢复常规监控效果；主体框和效果参数保留。")

    def set_background_color(self, value):
        self.settings["bg_color"] = value
        if value == "随机适配色":
            self.settings["bg_tint"] = adapted_tint(self.monitor_preview.image,
                                                    seed=int(self.settings.get("seed", 7)),
                                                    previous=self.settings.get("bg_tint"))
        self.monitor_preview.update()

    def begin_subject(self):
        self.comparison.split_button.setChecked(False)
        self.monitor_preview.begin_subject()
        self.note.setText("在照片上拖出独立的“主体”框，可连续框选多个；只用于符号化提取，"
                          "不会新增或修改监控框。按 Esc 结束框选。")

    def subject_box_changed(self):
        count = len(self.monitor_preview.subject_rects)
        self.settings["subject_mask"] = None
        self._automatic_subject_mask = None
        if not count:
            self.subject_status.setText("尚未框选主体：点“框选主体”框住主体，再提取。")
            self.note.setText("已清除主体选区并停止背景模糊，监控框不受影响。")
        elif self.monitor_preview.subject_mode:
            self.subject_status.setText(f"已框选 {count} 个主体框：可继续拖拽增加，"
                                        "按 Esc 结束后再点“提取主体”。")
            self.note.setText(f"已框选 {count} 个主体框；可继续框选，按 Esc 结束。")
        else:
            self.subject_status.setText(f"已框选 {count} 个主体框：点“提取主体”重新提取，"
                                        "监控框不受影响。")
            self.note.setText(f"主体框已更新为 {count} 个：请重新“提取主体”；该框独立于监控框。")
        self.update_panel_state()
        self.monitor_preview.update()

    def clear_subject(self):
        self.monitor_preview.subject_mode = False
        self.monitor_preview.subject_rects.clear()
        self.monitor_preview._rubber = None
        self.monitor_preview.setCursor(Qt.CursorShape.OpenHandCursor)
        self.subject_box_changed()

    def subject_boxes(self):
        """把独立主体框转成提取用的归一化框列表。"""
        return [MonitorBox(rect.x(), rect.y(), rect.width(), rect.height())
                for rect in self.monitor_preview.subject_rects
                if rect.width() > 0 and rect.height() > 0]

    @staticmethod
    def _subject_signature(rects):
        return [(round(rect.x(), 6), round(rect.y(), 6),
                 round(rect.width(), 6), round(rect.height(), 6)) for rect in rects]

    def extract_subject(self):
        if self._subject_worker and self._subject_worker.isRunning():
            return
        boxes = self.subject_boxes()
        if not boxes:
            self.note.setText("请先点“框选主体”在照片上框住主体，再提取；主体框独立于监控框。")
            self.statusBar().showMessage("未框选主体，无法提取。")
            return
        self.monitor_preview.subject_mode = False
        self.monitor_preview.setCursor(Qt.CursorShape.OpenHandCursor)
        self._subject_request = self._subject_signature(self.monitor_preview.subject_rects)
        self.extract_button.setEnabled(False)
        self.extract_button.setText("正在提取…")
        self.subject_status.setText(f"正在本机提取 {len(boxes)} 个主体框，稍候…")
        self.statusBar().showMessage("正在本机提取主体…")
        worker = SubjectMaskWorker(self.source_image, boxes, self)
        self._subject_worker = worker
        self.update_panel_state()
        self.refine_button.setEnabled(False)
        worker.extracted.connect(self._subject_extracted)
        worker.failed.connect(self._subject_failed)
        worker.finished.connect(self._subject_finished)
        worker.start()

    @Slot(object)
    def _subject_extracted(self, result):
        mask, failed = result
        request = self._subject_request
        if request is None or self._subject_signature(self.monitor_preview.subject_rects) != request:
            self.subject_status.setText("主体框已更改，本次提取结果已丢弃；请重新提取。")
            self.statusBar().showMessage("主体框已更改，提取结果未应用。")
            return
        self.settings["subject_mask"] = mask
        self._automatic_subject_mask = mask.copy()
        # 提取期间关闭效果时，仅保留结果，不重新打开用户已关闭的选项。
        self.update_panel_state()
        used = max(0, len(request)-failed)
        text = f"已按 {used} 个主体框提取完成。"
        if failed:
            text += f"另有 {failed} 个框未能提取，可调整后重试。"
        self.subject_status.setText(text+"可用“涂抹修正主体”补回漏选或擦除误选；重画主体框会清除修正。")
        if self.settings["invert"]:
            self.note.setText("已提取主体。可调整背景模糊强度，或用涂抹工具修正主体边缘。")
        self.statusBar().showMessage("主体提取完成。")
        self.monitor_preview.update()

    @Slot(str)
    def _subject_failed(self, message):
        self.subject_status.setText(f"主体提取失败：{message}")
        self.note.setText("主体提取失败：可把框调整为略大于主体后重试；手动框选与其他功能不受影响。")
        self.statusBar().showMessage("主体提取失败。")

    @Slot()
    def _subject_finished(self):
        self.extract_button.setText("提取主体")
        self._subject_worker = None
        self._subject_request = None
        self.update_panel_state()

    def refine_subject(self):
        if self._subject_worker and self._subject_worker.isRunning():return
        if self._mask_dialog is not None:
            self._mask_dialog.raise_();return
        from piccraft.surveillance.mask_refinement import MaskRefinementDialog
        self.monitor_preview.subject_mode=False
        self.monitor_preview.edit_mode="select"
        self.monitor_preview._rubber=None
        self.monitor_preview.setCursor(Qt.CursorShape.OpenHandCursor)
        dialog=MaskRefinementDialog(self.source_image,self.settings.get("subject_mask"),
                                    self._automatic_subject_mask,self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._mask_dialog=dialog
        def finished(answer):
            if answer==QDialog.DialogCode.Accepted:
                self.settings["subject_mask"]=dialog.result_mask()
                self.update_panel_state()
                self.note.setText("已应用主体选区，可调整背景模糊强度。" if has_subject(self.settings["subject_mask"])
                                  else "主体选区为空，背景模糊已暂停。")
                self.subject_status.setText("已应用涂抹修正；再次打开可继续编辑。重新提取或重画主体框会替换修正。")
                self.monitor_preview.update()
                self.statusBar().showMessage("主体选区已修正，预览和导出使用同一选区。")
            self._mask_dialog=None
        dialog.finished.connect(finished)
        dialog.open()

    def reset_magnifiers(self):
        for box in self.monitor_preview.boxes:
            box.zoom_x = box.zoom_y = box.zoom_size = None
        self.monitor_preview.update(); self.sync_box_list()
        self.statusBar().showMessage("放大框已恢复自动排布。")

    def set_magnifier_size(self, value):
        box = self.magnifier_box()
        if not box:
            return
        # 调整大小时仍然自动避让；只有直接拖动放大图才固定位置。
        box.zoom_size = value/100
        self.sync_magnifier()
        self.monitor_preview.update()

    def magnifier_box(self):
        target = self.magnifier_target.currentData()
        return next((box for box in self.monitor_preview.boxes if box.id == target), None)

    def selected_box(self):
        return next((box for box in self.monitor_preview.boxes if box.id == self.monitor_preview.selected_id), None)

    def sync_box_list(self):
        # 点击画布空白处会取消编辑选中态，放大尺寸仍指向上次调整的框。
        previous = self.magnifier_target.currentData()
        self.magnifier_target.blockSignals(True)
        self.magnifier_target.clear()
        self.box_list.blockSignals(True); self.box_list.clear()
        for i, box in enumerate(self.monitor_preview.boxes):
            lines = (box.label or "").splitlines()
            title = lines[0] if lines and lines[0].strip() else "无标签"
            self.box_list.addItem(f"框 {i+1} · {title}", box.id)
            self.magnifier_target.addItem(f"框 {i+1} · {title[:16]}", box.id)
        self.box_list.setCurrentIndex(self.box_list.findData(self.monitor_preview.selected_id)); self.box_list.blockSignals(False)
        box = self.selected_box()
        index = self.box_list.currentIndex() if box else self.magnifier_target.findData(previous)
        self.magnifier_target.setCurrentIndex(max(0, index))
        self.magnifier_target.blockSignals(False)
        text = box.label if box else ""
        if self.label_edit.toPlainText() != text:
            self.label_edit.blockSignals(True)
            self.label_edit.setPlainText(text)
            self.label_edit.blockSignals(False)
        self.sync_magnifier()
        self.update_panel_state()

    def sync_magnifier(self):
        box = self.magnifier_box()
        preview = self.monitor_preview
        width, height = preview.image.width(), preview.image.height()
        areas = magnifier_placements(width, height, preview.boxes, self.settings)
        area = next((area for candidate, area in areas if candidate is box), None)
        actual = round(max(area.width(), area.height()) * 100 / min(width, height)) if area else 0
        value = round(box.zoom_size * 100) if box and box.zoom_size is not None else actual or 20
        if self.magnifier_slider.value() != value:
            self.magnifier_slider.blockSignals(True)
            self.magnifier_slider.setValue(value)
            self.magnifier_slider.blockSignals(False)
        self.magnifier_value.setText(f"{self.magnifier_slider.value()}%")
        if not box:
            message = "请先手动添加监控框或自动识别人脸。"
        elif not area:
            message = "没有空间放置放大图，请移动或缩小监控框。"
        elif actual < value:
            message = f"为避开监控框，当前实际显示 {actual}%。拖动小图固定位置后可继续放大。"
        else:
            message = "放大图与监控框等比例。拖动小图可固定位置，拖右下角可等比缩放。"
        self.magnifier_hint.setText(message)

    def select_box(self, index):
        self.monitor_preview.selected_id = self.box_list.itemData(index) if index >= 0 else None
        self.monitor_preview.update(); self.sync_box_list()

    def set_label(self):
        box = self.selected_box()
        if not box:
            return
        raw = self.label_edit.toPlainText()
        if len(raw.splitlines()) > 4:
            trimmed = "\n".join(raw.splitlines()[:4])
            position = min(self.label_edit.textCursor().position(), len(trimmed))
            self.label_edit.blockSignals(True)
            self.label_edit.setPlainText(trimmed)
            cursor = self.label_edit.textCursor(); cursor.setPosition(position)
            self.label_edit.setTextCursor(cursor)
            self.label_edit.blockSignals(False)
            raw = trimmed
        box.label = raw
        self.monitor_preview.update(); self.sync_box_list()

    def image_for_export(self):
        return render_surveillance(self.source_image, self.monitor_preview.boxes, self.settings)

    def _prepare_close(self):
        running=[worker for worker in (self._detection_worker,self._subject_worker)
                 if worker and worker.isRunning()]
        if running:
            if not self._close_pending:
                self._close_pending=True
                self.setEnabled(False)
                self.note.setText("正在结束本地识别任务，完成后自动关闭窗口…")
                for worker in running:
                    worker.finished.connect(self.finish_pending_close)
                    worker.requestInterruption()
                # 检查状态与连接信号之间，最后一个任务也可能已经结束。
                self.finish_pending_close()
            return False
        return True

    @Slot()
    def finish_pending_close(self):
        if self._close_pending:
            if any(worker and worker.isRunning() for worker in (self._detection_worker,self._subject_worker)):
                return
            self._close_pending=False
            QTimer.singleShot(0,self.close)
