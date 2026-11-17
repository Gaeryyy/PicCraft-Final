"""背景拼贴的参数面板与预览调度。"""

from dataclasses import replace
import secrets
import threading

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QSlider, QScrollArea, QToolButton, QWidget, QStyle, QStyleOptionSlider,
)

from piccraft.common.editor import EditorWindow
import piccraft.collage.ascii_assets as ascii_assets
import piccraft.collage.outline as outline
from piccraft.collage.outline import OutlineSettings, build_structure, render_outline
from piccraft.common.palette import harmonious_colors, choose_recommended_color
import piccraft.collage.segmentation as segmentation


class PatternSizeSlider(QSlider):
    """小范围滑块点击即定位，不使用默认的一整页跳转。"""

    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setPageStep(1)
        self.setTracking(False)  # 松开后提交，避免拖动过程中同步渲染阻塞鼠标。

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            option=QStyleOptionSlider();self.initStyleOption(option)
            handle=self.style().subControlRect(QStyle.ComplexControl.CC_Slider,option,
                                               QStyle.SubControl.SC_SliderHandle,self)
            if not handle.contains(event.position().toPoint()):
                groove=self.style().subControlRect(QStyle.ComplexControl.CC_Slider,option,
                                                   QStyle.SubControl.SC_SliderGroove,self)
                position=round(event.position().x()-groove.x()-handle.width()/2)
                value=QStyle.sliderValueFromPosition(self.minimum(),self.maximum(),position,
                                                     max(1,groove.width()-handle.width()),option.upsideDown)
                self.setValue(value)
        super().mousePressEvent(event)


class PatternPicker(QWidget):
    """背景图案素材库：可多选，点击切换选中状态。"""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self._buttons = {}
        self._order = ascii_assets.pattern_names()
        for index, name in enumerate(self._order):
            button = QToolButton()
            button.setCheckable(True)
            button.setToolTip(name)
            button.setFixedSize(52, 52)
            button.setIconSize(QSize(46, 46))
            button.setStyleSheet(
                "QToolButton{border:1px solid #d4d9e1;border-radius:5px;background:#f7f8fa;}"
                "QToolButton:checked{border:1px solid #4a7bd0;background:#dde7f7;}")
            pixmap = ascii_assets.thumbnail(name, 92)
            if pixmap is None:
                button.setText("缺")
            else:
                button.setIcon(QIcon(pixmap))
            button.toggled.connect(self.changed)
            layout.addWidget(button, index // 6, index % 6)
            self._buttons[name] = button

    def selection(self):
        return tuple(name for name in self._order if self._buttons[name].isChecked())

    def set_selection(self, names):
        for name, button in self._buttons.items():
            button.blockSignals(True)
            button.setChecked(name in names)
            button.blockSignals(False)


class OutlineEditor(EditorWindow):
    maskReady = Signal(object)  # numpy bool 掩码 或 None

    def __init__(self, image, image_path, mode_index, mode_name, parent=None):
        super().__init__(image, image_path, mode_index, mode_name, parent)
        self.source_image = image.copy()
        self._closing = False
        self.preview_source = image.scaled(1000, 1000, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation) \
            if max(image.width(), image.height()) > 1000 else image
        self.recommended_colors = harmonious_colors(self.preview_source)
        self.settings = OutlineSettings(
            seed=secrets.randbits(32),
            pattern_color=choose_recommended_color(self.recommended_colors),
            fill_color="#ffffff",
        )
        self._structure = None
        self._structure_key = object()
        self._np_full = None
        self._mask_full_rows = None
        self._mask_preview_rows = None
        self._mask_version = 0
        self._interaction = None
        self.maskReady.connect(self._on_mask_ready)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.render_preview)
        self.base_note = "拖动画布可平移；右侧 + / − 缩放，适应按钮恢复视图。"
        self.note.setText(self.base_note)
        self.note.setWordWrap(True)
        self.preview.rectangleSelected.connect(self.accept_rectangle)
        self.preview.operationCanceled.connect(self.cancel_operation)

        # 替换占位参数面板。
        layout = self.centralWidget().layout()
        layout.removeWidget(self.parameters_panel)
        self.parameters_panel.hide()
        self.parameters_panel.deleteLater()
        panel = QFrame()
        self.parameters_panel = panel
        panel.setObjectName("panel")
        controls = QGridLayout(panel)
        controls.setContentsMargins(18, 14, 18, 14)
        controls.setHorizontalSpacing(20)
        controls.setVerticalSpacing(12)

        # 主体范围（模型自动 + 手动框选后备）。
        controls.addWidget(QLabel("主体范围"), 0, 0)
        self.region_hint = QLabel("正在识别主体轮廓……")
        self.region_hint.setWordWrap(True)
        self.region_hint.setObjectName("muted")
        controls.addWidget(self.region_hint, 0, 1, 1, 3)
        self.manual_region_button = QPushButton("手动框选主体")
        self.manual_region_button.clicked.connect(self.begin_region)
        controls.addWidget(self.manual_region_button, 1, 1, 1, 2)
        self.auto_region_button = QPushButton("恢复自动识别")
        self.auto_region_button.clicked.connect(self.clear_region)
        controls.addWidget(self.auto_region_button, 1, 3)

        # 背景图案素材库（可多选）。
        controls.addWidget(QLabel("背景图案（可多选）"), 2, 0)
        self.pattern_picker = PatternPicker()
        self.pattern_picker.set_selection(self.settings.patterns)
        self.pattern_picker.changed.connect(self.change_patterns)
        self.pattern_scroll = QScrollArea()
        self.pattern_scroll.setWidgetResizable(True)
        self.pattern_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.pattern_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pattern_scroll.setFixedHeight(126)
        self.pattern_scroll.setWidget(self.pattern_picker)
        controls.addWidget(self.pattern_scroll, 2, 1, 1, 3)

        # 图案颜色与大小。
        self.outline_swatch, self.outline_text, self.outline_choose, self.outline_recommend = \
            self.add_color_row(controls, 3, "图案颜色")
        self.outline_choose.clicked.connect(self.choose_outline_color)
        self.outline_recommend.clicked.connect(self.recommend_outline_color)
        self.scale_slider, self.scale_label = \
            self.add_slider(controls, "图案大小", 4, 1, 10, self.settings.pattern_scale,PatternSizeSlider())
        self.scale_label.setText(str(self.settings.pattern_scale))
        self.scale_slider.valueChanged.connect(self.change_pattern_scale)
        self.scale_slider.sliderMoved.connect(lambda value:self.scale_label.setText(str(value)))

        # 边界方式：横竖线（粗网格）/ 曲线（细分割）。
        self.style_combo = QComboBox()
        self.style_combo.addItems(["横竖线", "曲线"])
        self.style_combo.setCurrentText(self.settings.outline_style)
        self.style_combo.currentTextChanged.connect(self.change_outline_style)
        controls.addWidget(QLabel("边界方式"), 5, 0)
        controls.addWidget(self.style_combo, 5, 1)

        # 边界精细度（横竖线的网格数，越少越粗糙，越多越精细）。
        self.detail_slider, self.detail_label = \
            self.add_slider(controls, "边界精细度", 6, 4, 40, self.settings.outline_detail)
        self.detail_slider.valueChanged.connect(self.change_outline_detail)

        # 背景填色。
        self.fill_mode_combo = QComboBox()
        self.fill_mode_combo.addItems(["白色", "推荐色", "自选色"])
        self.fill_mode_combo.setCurrentText(self.settings.fill_mode)
        self.fill_mode_combo.currentTextChanged.connect(self.change_fill_mode)
        controls.addWidget(QLabel("填色方式"), 7, 0)
        controls.addWidget(self.fill_mode_combo, 7, 1)
        self.fill_swatch, self.fill_text, self.fill_choose, self.fill_recommend = \
            self.add_color_row(controls, 8, "填色颜色")
        self.fill_choose.clicked.connect(self.choose_fill_color)
        self.fill_recommend.clicked.connect(self.recommend_fill_color)

        # 填充边界偏移比例（正=向外保留背景，负=向内侵入主体）。
        self.fill_margin_slider, self.fill_margin_label = \
            self.add_slider(controls, "填充范围", 9, -20, 20, self.settings.fill_margin)
        self.fill_margin_label.setText("0")
        self.fill_margin_slider.valueChanged.connect(self.change_fill_margin)

        # 换一个方案。
        self.reroll_button = QPushButton("换一个方案")
        self.reroll_button.setObjectName("primary")
        self.reroll_button.clicked.connect(self.reroll_scheme)
        controls.addWidget(self.reroll_button, 10, 0, 1, 4)

        controls.setColumnStretch(1, 1)
        controls.setColumnStretch(3, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(220)
        scroll.setMaximumHeight(340)
        scroll.setWidget(panel)
        self.parameters_scroll = scroll
        for widget in [panel] + panel.findChildren(QWidget):
            widget.installEventFilter(self)
        for combo in panel.findChildren(QComboBox):
            combo.view().installEventFilter(self)
            combo.view().viewport().installEventFilter(self)
            combo.view().window().installEventFilter(self)
        layout.addWidget(scroll)

        self._refresh_color_rows()
        self._refresh_fill_mode_controls()
        # 先用启发式掩码立即出图，再后台跑 U2-Net 替换为精确掩码。
        self._mask_preview_rows = outline.subject_mask(self.preview_source, None)[0]
        self.render_preview()
        self._start_segmentation()

    # ---- 通用控件与事件 ---- #

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Wheel and hasattr(self, "parameters_scroll"):
            # 素材库自己有滚动条，滚轮交给它，否则整个参数区会一起滚。
            if isinstance(watched, QWidget) and self.pattern_scroll.isAncestorOf(watched):
                return False
            if isinstance(watched, QWidget):
                for combo in self.parameters_scroll.findChildren(QComboBox):
                    view = combo.view()
                    if view.isVisible() and (watched is view or view.isAncestorOf(watched)
                                             or watched.window() is view.window()):
                        self.scroll_wheel(view.verticalScrollBar(), event)
                        return True
            bar = self.parameters_scroll.verticalScrollBar()
            self.scroll_wheel(bar, event)
            return True
        return super().eventFilter(watched, event)

    @staticmethod
    def scroll_wheel(bar, event):
        delta = event.pixelDelta().y()
        if not delta:
            delta = event.angleDelta().y() / 120 * bar.singleStep() * 3
        bar.setValue(round(bar.value() - delta))
        event.accept()

    @staticmethod
    def add_slider(grid, title, row, minimum, maximum, value, slider=None):
        slider = slider if slider is not None else QSlider(Qt.Orientation.Horizontal)
        slider.setAccessibleName(title)
        slider.setRange(minimum, maximum)
        slider.setValue(value)
        label = QLabel(f"{value}")
        label.setMinimumWidth(150)
        grid.addWidget(QLabel(title), row, 0)
        grid.addWidget(slider, row, 1, 1, 2)
        grid.addWidget(label, row, 3)
        return slider, label

    def add_color_row(self, grid, row, title):
        grid.addWidget(QLabel(title), row, 0)
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        swatch = QLabel()
        swatch.setFixedSize(24, 18)
        text = QLabel()
        text.setStyleSheet("color:#646b76;")
        layout.addWidget(swatch)
        layout.addWidget(text)
        layout.addStretch(1)
        grid.addWidget(holder, row, 1)
        choose = QPushButton("选色…")
        recommend = QPushButton("推荐色")
        grid.addWidget(choose, row, 2)
        grid.addWidget(recommend, row, 3)
        return swatch, text, choose, recommend

    @staticmethod
    def set_swatch(swatch, text, color):
        swatch.setStyleSheet(f"background:{color}; border:1px solid #c8ced7; border-radius:3px;")
        text.setText(color)

    # ---- 主体识别 ---- #

    def _start_segmentation(self):
        if not segmentation.available():
            return

        source = self.source_image.copy()
        def work():
            try:
                result = segmentation.segment_mask(source)
            except Exception:
                result = None
            try:
                if not self._closing:self.maskReady.emit(result)
            except RuntimeError:
                pass  # 用户已关闭窗口，Qt 对象可能已经释放。

        threading.Thread(target=work, daemon=True).start()

    def _on_mask_ready(self, mask_np):
        if self._closing or mask_np is None:
            return
        self._np_full = mask_np
        self._mask_full_rows = segmentation.as_rows(mask_np)
        self._mask_preview_rows = segmentation.as_rows(
            segmentation.resize_mask(mask_np, self.preview_source.width(), self.preview_source.height()))
        self._mask_version += 1
        self._structure_key = object()
        self.render_preview()

    def _full_mask_rows(self):
        if self._mask_full_rows is None:
            self._mask_full_rows = outline.subject_mask(self.source_image, None)[0]
        return self._mask_full_rows

    # ---- 状态与渲染 ---- #

    def change_setting(self, **values):
        self.settings = replace(self.settings, **values)
        self.timer.start()

    def structure(self):
        key = (self.settings.seed, self.settings.region, self.settings.outline_style,
               self.settings.outline_detail, self._mask_version)
        if self._structure_key != key:
            try:
                self._structure = build_structure(self.preview_source, self.settings,
                                                  mask=self._mask_preview_rows)
            except (ValueError, MemoryError) as error:
                self.statusBar().showMessage(str(error))
                return self._structure or {"clip": [], "coverage": 0.0, "fallback": False}
            self._structure_key = key
        return self._structure

    def render_preview(self):
        data = self.structure()
        try:
            self.result_image = render_outline(self.preview_source, self.settings, data)
        except (ValueError, MemoryError) as error:
            self.statusBar().showMessage(str(error))
            return
        if self.preview.image.size() != self.result_image.size():
            self.preview.fit_view()
        self.preview.image = self.result_image
        self.preview.update()
        self._update_region_hint(data)

    def _update_region_hint(self, data):
        if self.settings.region is not None:
            if data["fallback"]:
                message = "自动识别未命中主体，已回退为手动框选的矩形轮廓。"
            else:
                message = f"已使用手动框选范围，识别主体覆盖 {data['coverage']:.0%}。"
        else:
            if data["coverage"] < .02:
                message = f"自动识别主体覆盖仅 {data['coverage']:.0%}，可尝试手动框选主体。"
            else:
                message = f"自动识别主体轮廓，覆盖约 {data['coverage']:.0%}。"
        self.region_hint.setText(message)

    def image_for_export(self):
        # 在原始分辨率上用同一掩码与随机结构渲染。
        try:
            structure = build_structure(self.source_image, self.settings, mask=self._full_mask_rows())
        except (ValueError, MemoryError) as error:
            self.statusBar().showMessage(str(error))
            return self.result_image
        return render_outline(self.source_image, self.settings, structure)

    # ---- 颜色 ---- #

    def _refresh_color_rows(self):
        self.set_swatch(self.outline_swatch, self.outline_text, self.settings.pattern_color)
        self.set_swatch(self.fill_swatch, self.fill_text, self.settings.fill_color)

    def _refresh_fill_mode_controls(self):
        mode = self.settings.fill_mode
        self.fill_choose.setEnabled(mode == "自选色")
        self.fill_recommend.setEnabled(mode == "推荐色")
        self.set_swatch(self.fill_swatch, self.fill_text, self.settings.fill_color)

    def choose_outline_color(self):
        color = QColorDialog.getColor(QColor(self.settings.pattern_color), self, "选择图案颜色")
        if color.isValid():
            self.change_setting(pattern_color=color.name())
            self._refresh_color_rows()

    def recommend_outline_color(self):
        color = choose_recommended_color(self.recommended_colors, self.settings.pattern_color)
        self.change_setting(pattern_color=color)
        self._refresh_color_rows()

    def change_fill_mode(self, value):
        if value == "白色":
            self.change_setting(fill_mode=value, fill_color="#ffffff")
        elif value == "推荐色":
            color = choose_recommended_color(self.recommended_colors, self.settings.fill_color)
            self.change_setting(fill_mode=value, fill_color=color)
        else:
            self.change_setting(fill_mode=value)
        self._refresh_fill_mode_controls()
        self._refresh_color_rows()

    def choose_fill_color(self):
        color = QColorDialog.getColor(QColor(self.settings.fill_color), self, "选择填色颜色")
        if color.isValid():
            self.change_setting(fill_color=color.name())
            self._refresh_color_rows()

    def recommend_fill_color(self):
        color = choose_recommended_color(self.recommended_colors, self.settings.fill_color)
        self.change_setting(fill_color=color)
        self._refresh_color_rows()

    # ---- 滑块、边界方式与换方案 ---- #

    def change_patterns(self):
        self.change_setting(patterns=self.pattern_picker.selection())

    def change_pattern_scale(self, value):
        self.scale_label.setText(f"{value}")
        self.change_setting(pattern_scale=value)

    def change_fill_margin(self, value):
        self.fill_margin_label.setText(f"{value:+d}" if value else "0")
        self.change_setting(fill_margin=value)

    def change_outline_style(self, value):
        self.change_setting(outline_style=value)

    def change_outline_detail(self, value):
        self.detail_label.setText(str(value))
        self.change_setting(outline_detail=value)

    def reroll_scheme(self):
        # 只重随机 ASCII 图案，掩码与颜色保持不变。
        self.change_setting(seed=secrets.randbits(32))

    # ---- 主体选区 ---- #

    def begin_region(self):
        self.cancel_operation()
        self._interaction = "region"
        self.region_hint.setText("拖出主体所在矩形区域；完成后按 Esc 返回拖动画布。")
        self.preview.set_tool("rect", QRectF(0, 0, self.preview_source.width(), self.preview_source.height()))
        self.note.setText("在原图上拖出主体所在矩形，用于描边与填色；Esc 取消。")

    def clear_region(self):
        self.cancel_operation()
        self.change_setting(region=None)

    def accept_rectangle(self, rectangle):
        if self._interaction != "region":
            return
        width, height = self.preview_source.width(), self.preview_source.height()
        rectangle = rectangle.intersected(QRectF(0, 0, width, height))
        if rectangle.width() < 4 or rectangle.height() < 4:
            self.preview.set_tool("rect", QRectF(0, 0, width, height))
            self.statusBar().showMessage("所选区域过小，请重新框选。")
            return
        region = (rectangle.x() / width, rectangle.y() / height,
                  rectangle.width() / width, rectangle.height() / height)
        self.cancel_operation()
        self.change_setting(region=region)

    def cancel_operation(self):
        self._interaction = None
        self.preview.set_tool("pan")
        self.note.setText(self.base_note)
        self.preview.update()

    def closeEvent(self, event):
        self._closing = True
        self.timer.stop()
        super().closeEvent(event)
