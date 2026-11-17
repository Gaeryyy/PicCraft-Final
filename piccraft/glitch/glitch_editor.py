"""数码故障：天空或手动选区内的压缩故障风格编辑器。"""

import random

from PySide6.QtCore import QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QSlider, QVBoxLayout, QWidget, QLayout, QGroupBox, QToolButton)

from piccraft.common.editor import EditorWindow, ImagePreview
from piccraft.glitch.glitch import PRESETS, PRESET_LABELS, defaults, render_glitch, sky_coverage
from piccraft.common.parameter_scroll import handle_parameter_wheel
from piccraft.surveillance.surveillance_detection import detect_faces
from piccraft.glitch.terminal import LAYOUTS as TERMINAL_LAYOUTS
from piccraft.glitch.terminal import defaults as terminal_defaults
from piccraft.glitch.terminal import render_terminal
from piccraft.glitch.terminal_controls import TerminalControls

PRESET_UI = {
    "tear": dict(block=22, rgb=4, streak=25, noise=10),
    "smear": dict(block=4, rgb=2, streak=85, noise=8),
    "vortex": dict(block=12, rgb=3, streak=30, noise=12),
}


class GlitchPreview(ImagePreview):
    selectionChanged = Signal()

    def __init__(self, image, parent=None):
        super().__init__(image, parent)
        self.selections = []
        self.manual_mode = False
        self.selection_enabled = True
        self._drag_origin = None
        self._drag_current = None

    def _normalized_drag(self):
        if self._drag_origin is None or self._drag_current is None:
            return None
        width, height = self.image.width(), self.image.height()
        left = max(0.0, min(width, min(self._drag_origin.x(), self._drag_current.x())))
        top = max(0.0, min(height, min(self._drag_origin.y(), self._drag_current.y())))
        right = max(0.0, min(width, max(self._drag_origin.x(), self._drag_current.x())))
        bottom = max(0.0, min(height, max(self._drag_origin.y(), self._drag_current.y())))
        if right-left < 4 or bottom-top < 4:
            return None
        return (left/width, top/height, (right-left)/width, (bottom-top)/height)

    def _draw_hint(self, painter, target, hint, top=False):
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(hint)+20
        if top:
            box = QRectF(12, 12, width, metrics.height()+8)
        else:
            box = QRectF(target.center().x()-width/2,
                         target.center().y()-metrics.height()/2-6,
                         width, metrics.height()+12)
        painter.fillRect(box, QColor(0, 0, 0, 150))
        painter.setPen(QColor("#ffffff"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, hint)

    def _draw_selection(self, painter, target, rect, index=None):
        x, y, width, height = rect
        area = QRectF(target.x()+x*target.width(), target.y()+y*target.height(),
                      width*target.width(), height*target.height())
        if not area.width() or not area.height():
            return
        painter.setPen(QPen(QColor(0, 0, 0, 190), 3, Qt.PenStyle.DashLine))
        painter.drawRect(area)
        painter.setPen(QPen(Qt.GlobalColor.white, 1, Qt.PenStyle.DashLine))
        painter.drawRect(area)
        for point in (area.topLeft(), area.topRight(), area.bottomLeft(), area.bottomRight()):
            painter.fillRect(QRectF(point.x()-3, point.y()-3, 6, 6),
                             QColor(Qt.GlobalColor.white))
        if index is not None:
            chip = QRectF(area.left()+3, area.top()+3, 22, 16)
            painter.fillRect(chip, QColor(0, 0, 0, 170))
            painter.setPen(QColor("#ffffff"))
            painter.drawText(chip, Qt.AlignmentFlag.AlignCenter, str(index))

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipRect(self.viewport_rect())
        target = self.image_rect()
        if not self.selection_enabled:
            return
        if not self.manual_mode:
            self._draw_hint(painter, target, "自动天空选区：拖动可改为手动框选", top=True)
            return
        for index, rect in enumerate(self.selections, 1):
            self._draw_selection(painter, target, rect, index)
        pending = self._normalized_drag()
        if pending:
            self._draw_selection(painter, target, pending)
        elif not self.selections:
            self._draw_hint(painter, target, "在照片上拖出矩形选区，可连续框选多处")

    def mousePressEvent(self, event):
        if not self.selection_enabled:
            return super().mousePressEvent(event)
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        pos = event.position()
        if not (self.viewport_rect().contains(pos) and self.image_rect().contains(pos)):
            return super().mousePressEvent(event)
        self.setFocus()
        self.manual_mode = True
        self._drag_origin = self.to_image(pos)
        self._drag_current = self._drag_origin
        self.update()
        event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_origin is None:
            return super().mouseMoveEvent(event)
        self._drag_current = self.to_image(event.position())
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._drag_origin is None:
            return super().mouseReleaseEvent(event)
        self._drag_current = self.to_image(event.position())
        rect = self._normalized_drag()
        self._drag_origin = self._drag_current = None
        if rect is not None:
            self.selections.append(rect)
            self.update()
            self.selectionChanged.emit()
        else:
            self.update()
        event.accept()

    def keyPressEvent(self, event):
        if not self.selection_enabled:
            return super().keyPressEvent(event)
        if event.key() == Qt.Key.Key_Escape and self._drag_origin is not None:
            self._drag_origin = self._drag_current = None
            self.update()
            return
        if event.key() == Qt.Key.Key_Escape and self.selections:
            self.selections.pop()
            self.update()
            self.selectionChanged.emit()
            return
        super().keyPressEvent(event)


class GlitchEditor(EditorWindow):
    def __init__(self, image, image_path, mode_index, mode_name, parent=None):
        super().__init__(image, image_path, mode_index, mode_name, parent)
        self.source_image = image.copy()
        self.preview_base = image.scaled(1000, 1000, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation)
        self._sky_coverage = sky_coverage(self.preview_base)
        self.settings = defaults()
        self.terminal_settings = terminal_defaults()
        self.style = "glitch"
        self._face_rects = None
        self._face_error = None
        self.glitch_preview = GlitchPreview(self.preview_base)
        layout = self.centralWidget().layout()
        layout.replaceWidget(self.preview, self.glitch_preview)
        self.preview.hide()
        self.preview.deleteLater()
        self.preview = self.glitch_preview
        self.note.setWordWrap(True)
        self._build_controls(layout)
        self.glitch_preview.selectionChanged.connect(self.selection_changed)
        self.refresh()

    def _build_controls(self, layout):
        layout.removeWidget(self.parameters_panel)
        self.parameters_panel.hide()
        self.parameters_panel.deleteLater()

        style_bar = QFrame()
        style_bar.setObjectName("panel")
        style_row = QHBoxLayout(style_bar)
        style_row.setContentsMargins(18, 10, 18, 10)
        style_row.addWidget(QLabel("风格"))
        self.style_combo = QComboBox()
        self.style_combo.addItem("压缩故障", "glitch")
        self.style_combo.addItem("终端美学", "terminal")
        style_row.addWidget(self.style_combo, 1)
        layout.addWidget(style_bar)

        panel = QFrame()
        panel.setObjectName("panel")
        content = QVBoxLayout(panel)
        content.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        content.setContentsMargins(18, 16, 18, 16)
        content.setSpacing(12)
        self.datamosh_panel = QWidget()
        controls = QVBoxLayout(self.datamosh_panel)
        controls.setContentsMargins(0,0,0,0);controls.setSpacing(16)
        controls.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.glitch_sections=[]
        def section(title):
            box=QGroupBox(title);grid=QGridLayout(box)
            grid.setContentsMargins(14,20,14,14);grid.setHorizontalSpacing(14);grid.setVerticalSpacing(12)
            grid.setColumnStretch(1,1);grid.setColumnStretch(2,1)
            controls.addWidget(box);self.glitch_sections.append(box)
            return grid
        def hint(text):
            label=QLabel(text);label.setWordWrap(True);label.setObjectName("muted");return label
        self.slider_labels={}
        def slider_row(grid,title,row,slider,key,suffix=""):
            slider.setAccessibleName(title)
            grid.addWidget(QLabel(title),row,0);grid.addWidget(slider,row,1,1,2)
            label=QLabel(f"{slider.value()}{suffix}");label.setMinimumWidth(55)
            slider.valueChanged.connect(lambda value:label.setText(f"{value}{suffix}"))
            grid.addWidget(label,row,3);self.slider_labels[key]=(label,suffix)
        # 1. 先确定作用区域，选区操作相邻。
        grid=section("1 · 作用区域")
        self.mode_combo=QComboBox();self.mode_combo.addItem("自动天空","sky");self.mode_combo.addItem("手动框选","manual")
        grid.addWidget(QLabel("区域来源"),0,0);grid.addWidget(self.mode_combo,0,1,1,3)
        self.manual_controls=QWidget();manual=QHBoxLayout(self.manual_controls);manual.setContentsMargins(0,0,0,0)
        self.add_selection_button=QPushButton("添加选区");self.add_selection_button.clicked.connect(self.begin_selection)
        self.clear_button=QPushButton("清除选区")
        manual.addWidget(self.add_selection_button);manual.addWidget(self.clear_button)
        grid.addWidget(self.manual_controls,1,1,1,3)
        self.selection_status=hint("");grid.addWidget(self.selection_status,2,0,1,4)
        self.face_check=QCheckBox("保护检测到的人脸")
        self.face_check.setChecked(bool(self.settings.get("protect_face",False)))
        self.face_check.setToolTip("仅保护检测到的人脸附近区域，不代表整个人体。")
        grid.addWidget(self.face_check,3,0,1,4)
        self.face_status=hint("");grid.addWidget(self.face_status,4,0,1,4)
        # 2. 预设、主强度及随机形态。
        grid=section("2 · 基础效果")
        self.preset_combo=QComboBox()
        for key,label in PRESET_LABELS.items():self.preset_combo.addItem(label,key)
        self.preset_combo.setToolTip("切换预设会载入对应效果参数，保留选区、人脸保护和随机种子。")
        grid.addWidget(QLabel("故障预设"),0,0);grid.addWidget(self.preset_combo,0,1,1,3)
        self.strength_slider=QSlider(Qt.Orientation.Horizontal);self.strength_slider.setRange(0,100);self.strength_slider.setValue(70)
        slider_row(grid,"效果强度",1,self.strength_slider,"strength","%")
        self.direction_combo=QComboBox()
        for label,key in (("水平","h"),("垂直","v"),("对角","diag")):self.direction_combo.addItem(label,key)
        grid.addWidget(QLabel("故障方向"),2,0);grid.addWidget(self.direction_combo,2,1,1,3)
        self.glitch_random_button=QPushButton("重新随机效果")
        self.glitch_random_button.setToolTip("只刷新随机形态，保留当前参数、选区和人脸保护。")
        self.reset_preset_button=QPushButton("恢复当前预设参数")
        self.reset_preset_button.setToolTip("恢复强度、方向和高级细节；保留预设、选区、人脸保护和随机种子。")
        self.reset_preset_button.clicked.connect(self.apply_preset)
        grid.addWidget(self.glitch_random_button,3,0,1,2);grid.addWidget(self.reset_preset_button,3,2,1,2)
        grid.addWidget(hint("预设载入效果参数；重新随机只更换形态，不改变选区和参数。"),4,0,1,4)
        # 3. 不同预设的细节参数，默认折叠。
        self.advanced_toggle=QToolButton();self.advanced_toggle.setText("3 · 高级细节")
        self.advanced_toggle.setCheckable(True);self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        controls.addWidget(self.advanced_toggle)
        self.advanced_content=QWidget();advanced=QGridLayout(self.advanced_content)
        advanced.setContentsMargins(14,0,14,8);advanced.setVerticalSpacing(12);advanced.setColumnStretch(1,1)
        advanced.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.block_slider=QSlider(Qt.Orientation.Horizontal);self.block_slider.setRange(4,60);self.block_slider.setValue(22)
        self.block_slider.setToolTip("相对尺寸刻度，按照片短边换算，不是固定原图像素。")
        self.block_row=QWidget();block_grid=QGridLayout(self.block_row);block_grid.setContentsMargins(0,0,0,0);block_grid.setColumnStretch(1,1)
        slider_row(block_grid,"故障块大小",0,self.block_slider,"block")
        advanced.addWidget(self.block_row,0,0,1,4)
        self.rgb_slider=QSlider(Qt.Orientation.Horizontal);self.rgb_slider.setRange(0,12);self.rgb_slider.setValue(4)
        self.rgb_slider.setToolTip("彩色通道错位的相对幅度，按照片尺寸换算。")
        self.streak_slider=QSlider(Qt.Orientation.Horizontal);self.streak_slider.setRange(0,100);self.streak_slider.setValue(25)
        self.noise_slider=QSlider(Qt.Orientation.Horizontal);self.noise_slider.setRange(0,100);self.noise_slider.setValue(10)
        slider_row(advanced,"彩色错位",1,self.rgb_slider,"rgb")
        slider_row(advanced,"拖影强度",2,self.streak_slider,"streak","%")
        slider_row(advanced,"噪点强度",3,self.noise_slider,"noise","%")
        advanced.addWidget(hint("故障块大小和彩色错位使用相对刻度，预览和导出按照片尺寸换算。"),4,0,1,4)
        controls.addWidget(self.advanced_content);self.advanced_content.hide()
        self.advanced_toggle.toggled.connect(self.toggle_advanced)
        content.addWidget(self.datamosh_panel)
        self.terminal_panel = TerminalControls(self.terminal_settings)
        self.terminal_panel.hide()
        self.reroll_button=self.glitch_random_button
        content.addWidget(self.terminal_panel)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setMinimumHeight(240)
        scroll.setMaximumHeight(340)
        scroll.setWidget(panel)
        self.parameters_scroll = scroll
        self.parameters_panel = panel
        layout.addWidget(scroll)

        self.preset_combo.currentIndexChanged.connect(self.apply_preset)
        self.mode_combo.currentIndexChanged.connect(self.set_mode)
        self.direction_combo.currentIndexChanged.connect(
            lambda: self.set_setting("direction", self.direction_combo.currentData()))
        self.strength_slider.valueChanged.connect(
            lambda value: self.set_setting("strength", value/100))
        self.block_slider.valueChanged.connect(
            lambda value: self.set_setting("block_px", value))
        self.rgb_slider.valueChanged.connect(
            lambda value: self.set_setting("rgb_px", value))
        self.streak_slider.valueChanged.connect(
            lambda value: self.set_setting("streak", value))
        self.noise_slider.valueChanged.connect(
            lambda value: self.set_setting("noise", value))
        self.clear_button.clicked.connect(self.clear_selection)
        self.glitch_random_button.clicked.connect(self.reroll)
        self.terminal_panel.reroll_button.clicked.connect(self.reroll)
        self.face_check.toggled.connect(self.toggle_face_protection)
        self.style_combo.currentIndexChanged.connect(self.set_style)
        self.terminal_panel.changed.connect(self.terminal_changed)
        for widget in [style_bar, panel] + style_bar.findChildren(QWidget) + panel.findChildren(QWidget):
            widget.installEventFilter(self)
        for combo in panel.findChildren(QComboBox)+[self.style_combo]:
            combo.view().installEventFilter(self)
            combo.view().viewport().installEventFilter(self)
            combo.view().window().installEventFilter(self)
        self.apply_preset()

    def apply_preset(self, *_):
        key = self.preset_combo.currentData()
        self.settings["preset"] = key
        values = PRESET_UI.get(key, PRESET_UI["tear"])
        self.block_slider.setEnabled(bool(PRESETS[key]["block"]))
        self.block_row.setVisible(bool(PRESETS[key]["block"]))
        for widget,value in ((self.strength_slider,70),(self.direction_combo,0)):
            blocker=QSignalBlocker(widget)
            widget.setValue(value) if isinstance(widget,QSlider) else widget.setCurrentIndex(value)
            del blocker
        self.settings.update(strength=.7,direction="h")
        for slider, value in ((self.block_slider, values["block"]),
                              (self.rgb_slider, values["rgb"]),
                              (self.streak_slider, values["streak"]),
                              (self.noise_slider, values["noise"])):
            blocker = QSignalBlocker(slider)
            slider.setValue(value)
            del blocker
        self.settings.update(block_px=values["block"], rgb_px=values["rgb"],
                             streak=values["streak"], noise=values["noise"])
        self.glitch_preview.manual_mode = self.mode_combo.currentData() == "manual"
        self.refresh()

    def toggle_advanced(self,expanded):
        self.advanced_content.setVisible(expanded)
        self.advanced_toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.datamosh_panel.layout().activate();self.datamosh_panel.updateGeometry()

    def begin_selection(self):
        self.mode_combo.setCurrentIndex(self.mode_combo.findData("manual"))
        self.glitch_preview.setCursor(Qt.CursorShape.CrossCursor)
        self.glitch_preview.setFocus()
        self.note.setText("在照片上拖出矩形添加选区，可连续添加；Esc 删除上一处。")

    def update_panel_state(self):
        if self.style != "glitch":return
        manual=self.settings["mode"]=="manual"
        count=len(self.settings.get("rects") or [])
        self.manual_controls.setVisible(manual)
        self.clear_button.setEnabled(manual and count>0)
        if manual:
            self.selection_status.setText(f"已选择 {count} 个区域；可继续添加，Esc 删除上一处。" if count
                                          else "尚未选择区域；点击“添加选区”后在照片上拖出矩形。")
        else:
            coverage=self._sky_coverage
            self.selection_status.setText(f"自动天空覆盖约 {coverage:.0%}；仅天空区域产生故障。" if coverage>=.01
                                          else "未识别到天空，请将区域来源切换为“手动框选”。")
        self.face_status.setVisible(self.settings["protect_face"])
        if self.settings["protect_face"]:
            count=len(self.settings.get("face_rects") or [])
            self.face_status.setText(f"人脸检测不可用，保护未生效：{self._face_error}" if self._face_error else
                                    f"已检测到 {count} 张人脸，保护其附近区域。" if count else
                                    "未检测到人脸，保护未生效；不影响其他区域的效果。")
        for key,slider in (("strength",self.strength_slider),("block",self.block_slider),
                           ("rgb",self.rgb_slider),("streak",self.streak_slider),("noise",self.noise_slider)):
            label,suffix=self.slider_labels[key];label.setText(f"{slider.value()}{suffix}")

    def set_mode(self):
        self.settings["mode"] = self.mode_combo.currentData()
        self.glitch_preview.manual_mode = self.settings["mode"] == "manual"
        self.refresh()

    def set_setting(self, key, value):
        self.settings[key] = value
        self.refresh()

    def selection_changed(self):
        self.settings["rects"] = [tuple(rect) for rect in self.glitch_preview.selections]
        if self.glitch_preview.selections:
            self.settings["mode"] = "manual"
            self.mode_combo.setCurrentIndex(1)
        self.refresh()

    def clear_selection(self):
        self.settings["rects"] = []
        self.settings["mode"] = "manual"
        self.glitch_preview.selections = []
        self.glitch_preview.manual_mode = True
        self.mode_combo.setCurrentIndex(1)
        self.refresh()

    def toggle_face_protection(self, checked):
        self.settings["protect_face"] = checked
        if checked and (self._face_rects is None or self._face_error):
            try:
                self._face_rects = [tuple(rect) for rect in detect_faces(self.source_image)]
                self._face_error = None
            except Exception as error:
                self._face_rects = []
                self._face_error = str(error)
        self.settings["face_rects"] = list(self._face_rects or [])
        self.refresh()

    def set_style(self):
        self.style = self.style_combo.currentData()
        self.reroll_button=self.terminal_panel.reroll_button if self.style=="terminal" else self.glitch_random_button
        terminal = self.style == "terminal"
        self.datamosh_panel.setVisible(not terminal)
        self.terminal_panel.setVisible(terminal)
        self.glitch_preview.selection_enabled = not terminal
        if terminal:
            self.glitch_preview._drag_origin = self.glitch_preview._drag_current = None
        self.refresh()

    def terminal_changed(self):
        self.refresh()

    def reroll(self):
        if self.style == "terminal":
            self.terminal_settings["seed"] = random.SystemRandom().randrange(1, 2**31)
        else:
            self.settings["seed"] = random.SystemRandom().randrange(1, 2**31)
        self.refresh()

    def refresh(self):
        self.update_panel_state()
        if self.style == "terminal":
            self.glitch_preview.image = render_terminal(self.preview_base,
                                                        self.terminal_settings)
            self.glitch_preview.update()
            layout = TERMINAL_LAYOUTS.get(self.terminal_settings.get("layout"), "水平条带")
            self.note.setText(f"终端美学 · {layout} · 代码密度 {self.terminal_settings['density']}"
                              f" · 字号 {self.terminal_settings['size']}：代码与故障只叠加在照片上，"
                              "导出按原图分辨率重绘；点击“重新随机排布与故障”更换形态。")
        else:
            self.glitch_preview.selections = list(self.settings.get("rects") or [])
            self.glitch_preview.image = render_glitch(self.preview_base, self.settings)
            self.glitch_preview.update()
            rects = self.settings.get("rects") or []
            if self.settings["mode"] == "sky":
                coverage = self._sky_coverage
                if coverage < .01:
                    self.note.setText("未识别到天空：请改用手动框选，或换一张带天空的照片。")
                else:
                    self.note.setText(f"自动天空：识别到约 {coverage:.0%} 画面，"
                                      "仅蒙版内发生故障；拖动鼠标可改为手动框选。")
            elif not rects:
                self.note.setText("拖出矩形选区开始，可连续框选多处；所有故障效果只作用于选区内。")
            else:
                self.note.setText(f"{PRESET_LABELS[self.settings['preset']]}：已框选 {len(rects)} 处，"
                                  "仅这些区域发生故障；Esc 删除上一处，“清除选区”全部恢复。")
            if self.settings.get("protect_face"):
                faces = self.settings.get("face_rects") or []
                suffix = (f" 已保护 {len(faces)} 张人脸。" if faces
                          else " 未检测到人脸，保护未生效。")
                self.note.setText(self.note.text()+suffix)
        self.statusBar().showMessage(
            f"{self.image_path.name}  ·  {self.source_image.width()} × {self.source_image.height()}")

    def eventFilter(self, watched, event):
        if handle_parameter_wheel(self.parameters_scroll, watched, event):
            return True
        return super().eventFilter(watched, event)

    def image_for_export(self):
        if self.style == "terminal":
            return render_terminal(self.source_image, self.terminal_settings)
        return render_glitch(self.source_image, self.settings)
