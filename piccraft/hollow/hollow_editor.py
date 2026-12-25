"""镂空拼接的参数面板与预览调度。"""

from dataclasses import replace
import secrets

from PySide6.QtCore import QEvent, QRectF, QSize, QTimer, Qt
from PySide6.QtGui import QColor
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QButtonGroup, QColorDialog, QComboBox, QFrame, QGridLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QSlider, QScrollArea, QCheckBox, QWidget,
    QVBoxLayout, QGroupBox, QToolButton,
)

from piccraft.common.editor import EditorWindow
from piccraft.hollow.hollow import HollowSettings, ManualCutout, canvas_geometry, normalized_region, render_hollow, fit_shape, shape_path
from piccraft.common.palette import harmonious_colors, choose_recommended_color
from piccraft.hollow.icon_shapes import asset_names, asset_metadata, asset_path, shape_icon, is_readable_shape
from piccraft.common.parameter_scroll import handle_parameter_wheel


FONT_CHOICES = (
    ("英语 · Arial", "Arial"), ("英语 · Georgia", "Georgia"),
    ("英语 · Times New Roman", "Times New Roman"), ("英语 · Impact", "Impact"),
    ("英语 · Arial Black", "Arial Black"), ("英语 · Comic Sans MS", "Comic Sans MS"),
    ("中文 · 微软雅黑", "Microsoft YaHei"), ("中文 · 宋体", "SimSun"),
    ("中文 · 黑体", "SimHei"), ("中文 · 楷体", "KaiTi"),
    ("中文 · 仿宋", "FangSong"), ("中文 · 等线", "DengXian"),
    ("日语 · Yu Gothic", "Yu Gothic"), ("日语 · Yu Mincho", "Yu Mincho"),
    ("日语 · Meiryo", "Meiryo"), ("日语 · MS Gothic", "MS Gothic"),
    ("韩语 · Malgun Gothic", "Malgun Gothic"),
    ("韩语 · Malgun Gothic Semilight", "Malgun Gothic Semilight"),
    ("韩语 · Gulim", "Gulim"), ("韩语 · Batang", "Batang"),
)


def default_panel(width, height):
    """与网页版一致，按长短边之差补齐，保留对称模式的比例范围。"""
    short = min(width, height)
    ratio = (100 * abs(width - height) + short // 2) // short if short else 100
    return ("下" if width > height else "右",
            100 if width == height else max(30, min(100, ratio)))


class HollowEditor(EditorWindow):
    def __init__(self, image, image_path, mode_index, mode_name, parent=None):
        super().__init__(image, image_path, mode_index, mode_name, parent)
        self.source_image = image.copy()
        self.recommended_colors = harmonious_colors(self.preview_source)
        side, ratio = default_panel(image.width(), image.height())
        self.settings = HollowSettings(seed=secrets.randbits(32), side=side, ratio=ratio,
                                       color=choose_recommended_color(self.recommended_colors))
        self._ratio_dialog = None
        self._interaction = None
        self._pending_source = None
        self.manual_history = []
        self.scene = []
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.render_preview)
        self.base_note = "拖动画布可平移；右侧 + / − 缩放，适应按钮恢复视图。"
        self.note.setText(self.base_note)
        self.note.setWordWrap(True)
        self.preview.rectangleSelected.connect(self.accept_rectangle)
        self.preview.pointClicked.connect(self.delete_at)
        self.preview.operationCanceled.connect(self.cancel_operation)
        layout = self.centralWidget().layout()
        layout.removeWidget(self.parameters_panel)
        self.parameters_panel.hide()
        self.parameters_panel.deleteLater()
        panel = QFrame()
        panel.setObjectName("panel")
        self.parameters_panel = panel
        sections = QVBoxLayout(panel)
        sections.setContentsMargins(18, 14, 18, 14)
        sections.setSpacing(18)
        self.parameter_sections = []

        def section(title):
            box = QGroupBox(title)
            grid = QGridLayout(box)
            grid.setContentsMargins(14, 20, 14, 14)
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(12)
            grid.setColumnStretch(1, 1)
            grid.setColumnStretch(2, 1)
            sections.addWidget(box)
            self.parameter_sections.append(box)
            return grid

        # 1. 图案外观：文字控件按需显示。
        controls = section("1 · 图案外观")
        self.shape_combo = QComboBox()
        self.shape_combo.addItems(["爱心", "圆点", "水滴", "音符", "星星", "文字"])
        self.shape_combo.setIconSize(QSize(32,32))
        self.shape_combo.setMaxVisibleItems(10)
        self.shape_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.shape_combo.setMinimumContentsLength(12)
        if asset_names():
            self.shape_combo.insertSeparator(self.shape_combo.count())
            for name in asset_names():
                self.shape_combo.addItem(shape_icon(asset_path(name)), name)
                self.shape_combo.setItemData(self.shape_combo.count()-1,
                                             f"来源：{asset_metadata(name)['source']}", Qt.ItemDataRole.ToolTipRole)
        self.shape_combo.setCurrentText(self.settings.shape)
        self.shape_combo.currentTextChanged.connect(self.change_shape)
        controls.addWidget(QLabel("镂空图案"), 0, 0)
        controls.addWidget(self.shape_combo, 0, 1, 1, 3)
        self.text_button = QPushButton("输入文字…")
        self.text_button.clicked.connect(self.edit_text)
        controls.addWidget(self.text_button, 1, 1, 1, 3)
        self.font_title = QLabel("文字字体")
        self.font_combo = QComboBox()
        self.font_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.font_combo.setMinimumContentsLength(16)
        installed = set(QFontDatabase.families())
        for label, family in FONT_CHOICES:
            if family in installed:self.font_combo.addItem(label, family)
        if not self.font_combo.count():
            for family in sorted(installed):self.font_combo.addItem(family, family)
        self.font_combo.setCurrentIndex(max(0, self.font_combo.findData(self.settings.font_family)))
        if self.font_combo.currentData():
            self.settings = replace(self.settings, font_family=self.font_combo.currentData())
        self.font_combo.setToolTip("列出本机已安装的常用字体；缺失字符由系统回退字体显示。")
        self.font_combo.currentIndexChanged.connect(
            lambda _: self.change_setting(font_family=self.font_combo.currentData()))
        controls.addWidget(self.font_title, 2, 0)
        controls.addWidget(self.font_combo, 2, 1, 1, 3)
        self.size_slider, self.size_label = self.add_slider(controls, "图案大小", 3, 40, 200, 100)
        self.size_slider.valueChanged.connect(self.change_size)
        self.count_slider, self.count_label = self.add_slider(controls, "自动图案数量", 4, 1, 60, 20)
        self.count_label.setText("20 个")
        self.count_slider.valueChanged.connect(self.change_count)

        # 2. 拼接与色块：位置按钮、尺寸及颜色放在一起。
        controls = section("2 · 拼接与色块")
        self.placement_combo = QComboBox()
        self.placement_combo.addItems(["对称镂空", "随机散落"])
        self.placement_combo.currentTextChanged.connect(self.change_placement)
        controls.addWidget(QLabel("拼接方式"), 0, 0)
        controls.addWidget(self.placement_combo, 0, 1, 1, 3)
        self.side_combo = QComboBox(panel)  # 保留同步接口，不再作为下拉框显示。
        self.side_combo.addItems(["右", "左", "上", "下"])
        self.side_combo.currentTextChanged.connect(self.change_side)
        self.side_combo.hide()
        self.side_group = QButtonGroup(self)
        self.side_buttons = {}
        side_row = QHBoxLayout()
        for name in ("上", "下", "左", "右"):
            button = QPushButton(name);button.setCheckable(True)
            button.clicked.connect(lambda checked=False, value=name:self.change_side(value))
            self.side_group.addButton(button);self.side_buttons[name]=button;side_row.addWidget(button)
        controls.addWidget(QLabel("色块位置"), 1, 0)
        controls.addLayout(side_row, 1, 1, 1, 3)
        self.symmetry_title = QLabel("对称规则")
        self.symmetry_combo = QComboBox()
        self.symmetry_combo.addItems(["严格模式", "文字特殊模式"])
        self.symmetry_combo.setToolTip("严格模式镜像图案与碎片；文字特殊模式只镜像位置，保持文字及颜文字素材可读。")
        self.symmetry_combo.currentTextChanged.connect(lambda value:self.change_setting(symmetry=value))
        controls.addWidget(self.symmetry_title, 2, 0)
        controls.addWidget(self.symmetry_combo, 2, 1, 1, 3)
        self.ratio_slider, self.ratio_label = self.add_slider(controls, "色块宽度", 3, 30, 100, self.settings.ratio)
        self.ratio_title = controls.itemAtPosition(3,0).widget()
        self.ratio_slider.setTracking(False)
        self.ratio_slider.setToolTip("对称模式只允许缩短，松开后确认裁切；随机散落可缩短或加长。")
        self.ratio_slider.valueChanged.connect(self.change_ratio)
        self.restore_button = QPushButton("恢复等大")
        self.restore_button.clicked.connect(self.restore_panel)
        self.crop_lock = QCheckBox("裁切提醒：已锁定")
        self.crop_lock.setChecked(True)
        self.crop_lock.setToolTip("取消勾选后，缩短对称色块不再弹出确认。")
        self.crop_lock.toggled.connect(lambda locked:self.crop_lock.setText("裁切提醒：已锁定" if locked else "裁切提醒：已解锁"))
        ratio_options = QHBoxLayout()
        ratio_options.addWidget(self.restore_button);ratio_options.addWidget(self.crop_lock);ratio_options.addStretch()
        controls.addLayout(ratio_options, 4, 1, 1, 3)
        color_row = QHBoxLayout()
        self.color_swatch = QLabel();self.color_swatch.setFixedSize(28,24)
        self.color_label = QLabel(self.settings.color)
        color_button = QPushButton("自选颜色…");color_button.clicked.connect(self.choose_color)
        recommended_button = QPushButton("随机推荐色");recommended_button.clicked.connect(self.refresh_color)
        color_row.addWidget(self.color_swatch);color_row.addWidget(self.color_label)
        color_row.addWidget(color_button);color_row.addWidget(recommended_button);color_row.addStretch()
        controls.addWidget(QLabel("色块颜色"), 5, 0)
        controls.addLayout(color_row, 5, 1, 1, 3)

        # 3. 自动分布：选择方式与重新随机分开。
        controls = section("3 · 图案分布")
        self.distribution_group = QButtonGroup(self)
        distribution_row = QHBoxLayout()
        for title, value in (("均衡", "均衡镂空"), ("集中", "集中镂空")):
            button = QPushButton(title);button.setCheckable(True);button.setProperty("distribution", value)
            button.clicked.connect(lambda checked=False, name=value:self.refresh_distribution(name))
            self.distribution_group.addButton(button);distribution_row.addWidget(button)
        self.randomize_button = QPushButton("重新随机位置")
        self.randomize_button.setToolTip("重新生成当前分布的位置；清除删除记录，保留手动添加的图案。")
        self.randomize_button.clicked.connect(self.reroll_distribution)
        distribution_row.addWidget(self.randomize_button)
        controls.addWidget(QLabel("分布方式"), 0, 0)
        controls.addLayout(distribution_row, 0, 1, 1, 3)
        self.region_controls = QWidget()
        region_grid = QGridLayout(self.region_controls);region_grid.setContentsMargins(0,0,0,0)
        self.region_button = QPushButton("框选分布区域");self.region_button.clicked.connect(self.choose_regions)
        self.clear_region_button = QPushButton("清除区域");self.clear_region_button.clicked.connect(self.clear_regions)
        region_grid.addWidget(self.region_button, 0, 0);region_grid.addWidget(self.clear_region_button, 0, 1)
        self.region_label = QLabel();self.region_label.setWordWrap(True);self.region_label.setObjectName("muted")
        region_grid.addWidget(self.region_label, 1, 0, 1, 2)
        controls.addWidget(self.region_controls, 1, 1, 1, 3)
        self.overlap_combo = QComboBox()
        self.overlap_combo.addItem("是",True);self.overlap_combo.addItem("否",False)
        self.overlap_combo.currentIndexChanged.connect(
            lambda _:self.change_setting(allow_overlap=self.overlap_combo.currentData()))
        self.overlap_combo.setToolTip("选择否时，两侧图案均避让；空间不足会减少实际生成数量。")
        controls.addWidget(QLabel("允许图案重叠"), 2, 0)
        controls.addWidget(self.overlap_combo, 2, 1, 1, 3)
        self.overlap_hint = QLabel("图案过密时，实际数量可能不足；可先缩小图案。")
        self.overlap_hint.setWordWrap(True);self.overlap_hint.setObjectName("muted")
        controls.addWidget(self.overlap_hint, 3, 1, 1, 3)

        # 4. 局部修整：默认折叠，删除工具明确区分作用范围。
        self.local_toggle = QToolButton()
        self.local_toggle.setText("4 · 局部修整")
        self.local_toggle.setCheckable(True)
        self.local_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.local_toggle.setArrowType(Qt.ArrowType.RightArrow)
        sections.addWidget(self.local_toggle)
        self.local_tools = QFrame();local_grid = QGridLayout(self.local_tools)
        local_grid.setContentsMargins(14,0,14,8)
        self.add_button = QPushButton("添加图案");self.add_button.clicked.connect(self.begin_add)
        self.delete_scope_combo = QComboBox()
        self.delete_scope_combo.addItem("整对删除", "pair")
        self.delete_scope_combo.addItem("仅删色块侧", "fragment")
        self.delete_scope_combo.setToolTip("整对删除：同时删除镂空与碎片；仅删色块侧：保留原图镂空。")
        self.delete_scope_combo.currentIndexChanged.connect(self.change_delete_scope)
        self.delete_button = QPushButton("删除图案");self.delete_button.clicked.connect(self.begin_selected_delete)
        self.undo_button = QPushButton("撤销增删");self.undo_button.clicked.connect(self.undo_manual)
        self.pan_button = QPushButton("移动画布");self.pan_button.clicked.connect(self.cancel_operation)
        self.pan_button.setToolTip("退出当前工具并拖动画布；也可按 Esc。")
        local_grid.addWidget(self.add_button,0,0);local_grid.addWidget(self.delete_button,0,1)
        local_grid.addWidget(self.delete_scope_combo,0,2);local_grid.addWidget(self.undo_button,0,3)
        local_grid.addWidget(self.pan_button,0,4)
        local_hint = QLabel("先选择工具，再在预览中操作；Esc 返回移动画布。撤销仅作用于局部增删。")
        local_hint.setWordWrap(True);local_hint.setObjectName("muted")
        local_grid.addWidget(local_hint,1,0,1,5)
        sections.addWidget(self.local_tools);self.local_tools.hide()
        self.local_toggle.toggled.connect(self.toggle_local_tools)
        sections.addStretch()
        self.update_control_visibility()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(240)
        scroll.setMaximumHeight(330)
        scroll.setWidget(panel)
        self.parameters_scroll = scroll
        # 参数区滚轮只用于滚动面板，避免悬停在滑块/下拉框上误改参数。
        for widget in [panel]+panel.findChildren(QWidget):
            widget.installEventFilter(self)
        for combo in panel.findChildren(QComboBox):
            combo.view().installEventFilter(self)
            combo.view().viewport().installEventFilter(self)
            combo.view().window().installEventFilter(self)
        layout.addWidget(scroll)
        self.render_preview()

    def update_control_visibility(self):
        text = self.settings.shape == "文字"
        symmetric = self.settings.placement == "对称镂空"
        concentrated = self.settings.distribution == "集中镂空"
        for widget in (self.text_button, self.font_title, self.font_combo):
            widget.setVisible(text)
        self.text_button.setEnabled(text)
        self.font_combo.setEnabled(text)
        # 文字和颜文字素材也需保留正向阅读的选项。
        for widget in (self.symmetry_title, self.symmetry_combo):
            widget.setVisible(symmetric and is_readable_shape(self.settings.shape))
        self.symmetry_combo.setEnabled(symmetric)
        self.restore_button.setVisible(symmetric)
        self.crop_lock.setVisible(symmetric)
        self.region_controls.setVisible(concentrated)
        self.region_button.setEnabled(concentrated)
        self.clear_region_button.setEnabled(bool(self.settings.source_region or self.settings.target_region))
        if not self.settings.source_region:
            self.region_label.setText("在原图框选一次，色块侧自动镜像。" if symmetric else "先框选原图区域，再框选色块区域；Esc 取消整次选择。")
        elif symmetric:
            self.region_label.setText("已设置原图区域，色块侧自动镜像。")
        elif not self.settings.target_region:
            self.region_label.setText("已设置原图区域；可重新框选，为两侧分别指定区域。")
        else:
            self.region_label.setText("已设置两侧区域，图案仅在各自区域内分布。")
        self.overlap_hint.setVisible(not self.settings.allow_overlap)
        self.ratio_title.setText("色块宽度" if self.settings.side in ("左", "右") else "色块高度")
        self.ratio_slider.setAccessibleName(self.ratio_title.text())
        for button in self.distribution_group.buttons():
            button.setChecked(button.property("distribution") == self.settings.distribution)
        self.side_buttons[self.settings.side].setChecked(True)
        self.side_combo.blockSignals(True)
        self.side_combo.setCurrentText(self.settings.side)
        self.side_combo.blockSignals(False)
        self.color_label.setText(self.settings.color)
        self.color_swatch.setStyleSheet(f"background:{self.settings.color};border:1px solid #b8bec8;border-radius:3px;")

    def toggle_local_tools(self, expanded):
        self.local_tools.setVisible(expanded)
        self.local_toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        if not expanded and self._interaction in ("add", "delete", "hide-fragment"):
            self.cancel_operation()
        if expanded:
            QTimer.singleShot(0, lambda:self.parameters_scroll.ensureWidgetVisible(self.local_tools))

    def begin_selected_delete(self):
        if self.delete_scope_combo.currentData() == "fragment":self.begin_hide_fragment()
        else:self.begin_delete()

    def change_delete_scope(self, *_):
        if self._interaction in ("delete", "hide-fragment"):
            self.begin_selected_delete()

    def eventFilter(self, watched, event):
        if hasattr(self,"parameters_scroll") and handle_parameter_wheel(self.parameters_scroll,watched,event):
            return True
        return super().eventFilter(watched,event)

    @staticmethod
    def add_slider(grid, title, row, minimum, maximum, value):
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setAccessibleName(title)
        slider.setRange(minimum, maximum)
        slider.setValue(value)
        label = QLabel(f"{value}%")
        label.setMinimumWidth(150)
        grid.addWidget(QLabel(title), row, 0)
        grid.addWidget(slider, row, 1, 1, 2)
        grid.addWidget(label, row, 3)
        return slider, label

    def change_setting(self, **values):
        if self._interaction and any(key in values for key in ("ratio","side","placement","distribution","source_region","target_region")):
            self.cancel_operation()
        self.settings = replace(self.settings, **values)
        self.update_control_visibility()
        if self.settings.manual and {"shape", "text", "font_family"}.intersection(values):
            self.timer.stop()
            self.render_preview()
            return
        self.timer.start()

    def visible_rects(self):
        width,height = self.preview_source.width(),self.preview_source.height()
        _,origin,panel = canvas_geometry(width,height,self.settings)
        return QRectF(origin.x(),origin.y(),width,height),panel

    @staticmethod
    def relative_rect(rect, parent):
        rect = rect.intersected(parent)
        return ((rect.x()-parent.x())/parent.width(),(rect.y()-parent.y())/parent.height(),
                rect.width()/parent.width(),rect.height()/parent.height())

    def refresh_region_overlays(self):
        self.preview.regions = []
        if self.settings.distribution != "集中镂空":
            return
        photo,panel = self.visible_rects()
        for region,area in ((self.settings.source_region,photo),
                            (self.settings.target_region,panel) if self.settings.placement == "随机散落" else (None,panel)):
            if region:
                rect = normalized_region(region,area.width(),area.height())
                rect.translate(area.topLeft())
                self.preview.regions.append(rect)

    def prepare_interaction(self):
        self.cancel_operation()
        self.timer.stop()
        self.render_preview()

    def choose_regions(self):
        self.prepare_interaction()
        self._interaction = "source-region"
        photo,_ = self.visible_rects()
        self.preview.set_tool("rect",photo)
        self.note.setText("第 1 步：在原图上拖出矩形分散区域。Esc 可取消。")

    def clear_regions(self):
        self.cancel_operation()
        self.change_setting(source_region=None,target_region=None)
        self.region_label.setText("已清除区域限制。集中模式可重新框选。")

    def cancel_operation(self):
        self._interaction = None
        self._pending_source = None
        self.preview.set_tool("pan")
        self.note.setText(self.base_note)
        self.refresh_region_overlays()
        self.preview.update()

    def begin_add(self):
        self.prepare_interaction()
        self._interaction = "add"
        photo,_ = self.visible_rects()
        allowed = QRectF(photo)
        if self.settings.distribution == "集中镂空" and self.settings.source_region:
            allowed = normalized_region(self.settings.source_region,photo.width(),photo.height())
            allowed.translate(photo.topLeft())
        self.preview.set_tool("rect",allowed)
        self.note.setText("在原图中框选一个矩形，放入当前图案；保持比例，大小尽量贴合矩形。Esc 取消。")

    def begin_delete(self):
        self.prepare_interaction()
        self._interaction = "delete"
        self.preview.set_tool("delete")
        self.note.setText("点击任一镂空或对应碎片，删除这一对图案。可连续删除；Esc 返回拖动画布。")

    def begin_hide_fragment(self):
        self.prepare_interaction()
        self._interaction = "hide-fragment"
        self.preview.set_tool("delete")
        self.note.setText("点击纯色色块上的单个图案以移除，仅保留原图镂空。可连续操作；Esc 返回拖动画布。")

    def remember_manual_edit(self):
        self.manual_history.append((self.settings.manual,self.settings.excluded,self.settings.hidden_fragments))

    def accept_rectangle(self, rectangle):
        photo,panel = self.visible_rects()
        operation = self._interaction
        area = panel if operation == "target-region" else photo
        rectangle = rectangle.intersected(area)
        if rectangle.isEmpty():
            self.preview.set_tool("rect",area)
            self.statusBar().showMessage("请在提示的原图或色块内框选。")
            return
        if operation == "source-region":
            source = self.relative_rect(rectangle,photo)
            if self.settings.placement == "对称镂空":
                self.change_setting(source_region=source,target_region=None)
                self.region_label.setText("已设置原图分散区域，色块侧镜像对应。")
                self.cancel_operation()
            else:
                self._pending_source = source
                self._interaction = "target-region"
                self.preview.regions = [rectangle]
                self.preview.set_tool("rect",panel)
                self.note.setText("第 2 步：在纯色色块上拖出碎片分散区域。完成前按 Esc 可取消整次选择。")
        elif operation == "target-region":
            source = self._pending_source
            target = self.relative_rect(rectangle,panel)
            self.change_setting(source_region=source,target_region=target)
            self.region_label.setText("已设置原图区域与色块区域，图案仅在各自区域内分布。")
            self.cancel_operation()
        elif operation == "add":
            if not self.settings.allow_overlap:
                candidate = fit_shape(shape_path(self.settings.shape,self.settings.text,self.settings.font_family),rectangle).boundingRect()
                if any(candidate.intersects(item.source.boundingRect()) for item in self.scene):
                    self.preview.set_tool("rect",self.preview.allowed_rect or photo)
                    self.statusBar().showMessage("所选区域与现有图案重叠，请重新框选，或将“允许图案重叠”设为“是”。")
                    return
            self.remember_manual_edit()
            manual = ManualCutout(f"manual:{secrets.token_hex(6)}",self.relative_rect(rectangle,photo))
            self.change_setting(manual=self.settings.manual+(manual,))
            self.cancel_operation()
            self.statusBar().showMessage("已添加一对图案，可点击“撤销增删”撤销。")

    def delete_at(self, point):
        if self._interaction not in ("delete","hide-fragment"):
            return
        self.timer.stop()
        self.render_preview()
        candidates = list(reversed(self.scene))
        if self._interaction == "hide-fragment":
            _,panel = self.visible_rects()
            if not panel.contains(point):
                self.statusBar().showMessage("请点击纯色色块上的图案，原图镂空不会删除。")
                return
            candidates = [item for item in candidates if not item.destination.isEmpty()]
            hit = next((item for item in candidates if item.destination.contains(point)),None)
            if hit is None:
                hit = next((item for item in candidates if item.destination.boundingRect().contains(point)),None)
            if hit:
                self.remember_manual_edit()
                self.change_setting(hidden_fragments=self.settings.hidden_fragments+(hit.key,))
                self.timer.stop()
                self.render_preview()
                self.statusBar().showMessage("已移除色块上的图案，原图镂空保持不变。可用“撤销增删”恢复。")
            else:
                self.statusBar().showMessage("此处没有可移除的碎片，请点击图案主体或轮廓内。")
            return
        hit = next((item for item in candidates if item.source.contains(point) or item.destination.contains(point)),None)
        if hit is None:
            hit = next((item for item in candidates if item.source.boundingRect().contains(point) or item.destination.boundingRect().contains(point)),None)
        if hit:
            self.remember_manual_edit()
            self.change_setting(excluded=self.settings.excluded+(hit.key,))
            self.timer.stop()
            self.render_preview()
            self.statusBar().showMessage("已删除一对图案，其他图案保持位置不变。")
        else:
            self.statusBar().showMessage("此处没有图案，请点击图案主体或轮廓内。")

    def undo_manual(self):
        if not self.manual_history:
            self.statusBar().showMessage("暂无可撤销的增删操作。")
            return
        manual,excluded,hidden_fragments = self.manual_history.pop()
        self.cancel_operation()
        self.change_setting(manual=manual,excluded=excluded,hidden_fragments=hidden_fragments)

    def refresh_distribution(self, value):
        if value == self.settings.distribution:
            return
        self.cancel_operation()
        self.manual_history.clear()
        self.change_setting(distribution=value, seed=secrets.randbits(32),excluded=(),hidden_fragments=())

    def reroll_distribution(self):
        self.cancel_operation()
        self.manual_history.clear()
        self.change_setting(seed=secrets.randbits(32), excluded=(), hidden_fragments=())

    def change_size(self, value):
        self.size_label.setText(f"{value}%")
        self.change_setting(scale=value)

    def change_ratio(self, value):
        if self._ratio_dialog is not None:
            return
        if self.settings.placement == "对称镂空":
            previous = self.settings.ratio
            if value > previous:
                self.set_ratio_slider(previous)
                self.statusBar().showMessage("对称模式只允许缩短；点击“恢复等大”可恢复尺寸。")
                return
            if value < previous and self.crop_lock.isChecked():
                # 离开滑块回调后再显示，不进入嵌套事件循环，也不保留鼠标捕获。
                self.ratio_slider.setSliderDown(False)
                self.ratio_slider.releaseMouse()
                self.set_ratio_slider(previous)
                self.ratio_slider.setEnabled(False)
                box = QMessageBox(QMessageBox.Icon.Warning,"确认裁切色块",
                    "将裁掉色块外边缘，部分图案可能被截断或舍弃。是否继续？\n解锁“裁切提醒”后不再提示。",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,self)
                box.setDefaultButton(QMessageBox.StandardButton.No)
                box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
                self._ratio_dialog = box
                def finish(answer):
                    self._ratio_dialog = None
                    self.ratio_slider.setEnabled(True)
                    if answer == QMessageBox.StandardButton.Yes:
                        self.set_ratio_slider(value)
                        self.change_setting(ratio=value)
                    else:
                        self.set_ratio_slider(previous)
                box.finished.connect(finish)
                QTimer.singleShot(0,box.open)
                return
        self.ratio_label.setText(f"{value}%")
        self.change_setting(ratio=value)

    def set_ratio_slider(self, value):
        self.ratio_slider.blockSignals(True)
        self.ratio_slider.setValue(value)
        self.ratio_slider.blockSignals(False)
        self.ratio_label.setText(f"{value}%")

    def restore_panel(self):
        self.set_ratio_slider(100)
        self.change_setting(ratio=100)

    def change_placement(self, value):
        self.cancel_operation()
        symmetric = value == "对称镂空"
        ratio = min(100, self.settings.ratio) if symmetric else self.settings.ratio
        self.ratio_slider.blockSignals(True)
        self.ratio_slider.setMaximum(100 if symmetric else 180)
        self.ratio_slider.blockSignals(False)
        self.set_ratio_slider(ratio)
        self.symmetry_combo.setEnabled(symmetric)
        self.restore_button.setEnabled(symmetric)
        self.change_setting(placement=value, ratio=ratio)

    def change_side(self, value):
        self.cancel_operation()
        self.change_setting(side=value)

    def change_count(self, value):
        self.count_label.setText(f"{value} 个")
        self.change_setting(count=value)

    def change_shape(self, value):
        if value == "文字":
            if not self.edit_text():
                self.shape_combo.blockSignals(True)
                self.shape_combo.setCurrentText(self.settings.shape)
                self.shape_combo.blockSignals(False)
                return
        self.text_button.setEnabled(value == "文字")
        self.font_combo.setEnabled(value == "文字")
        self.change_setting(shape=value)

    def edit_text(self):
        dialog = QInputDialog(self)
        dialog.setWindowTitle("文字镂空")
        dialog.setLabelText("输入镂空文字（最多 20 个字符）：")
        dialog.setTextValue(self.settings.text)
        line = dialog.findChild(QLineEdit)
        if line:
            line.setMaxLength(20)
        if not dialog.exec():
            return False
        text = dialog.textValue().strip()[:20]
        if not text:
            QMessageBox.information(self, "请输入文字", "镂空文字不能为空。")
            return False
        self.text_button.setText(f"文字：{text[:8]}…" if len(text) > 8 else f"文字：{text}")
        self.change_setting(text=text)
        return True

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.settings.color), self, "选择拼接纯色")
        if color.isValid():
            self.color_label.setText(f"当前颜色：{color.name()}")
            self.change_setting(color=color.name())

    def refresh_color(self):
        color = choose_recommended_color(self.recommended_colors, self.settings.color)
        self.color_label.setText(f"当前颜色：{color}")
        self.change_setting(color=color)

    def render_preview(self):
        try:
            self.result_image,self.scene = render_hollow(self.preview_source,self.settings,with_layout=True)
        except (ValueError, MemoryError) as error:
            self.statusBar().showMessage(str(error))
            return
        if self.preview.image.size() != self.result_image.size():
            self.preview.fit_view()
        self.preview.image = self.result_image
        self.comparison.photo_rect = self.visible_rects()[0]
        self.refresh_region_overlays()
        self.preview.update()
        size, _, _ = canvas_geometry(self.source_image.width(), self.source_image.height(), self.settings)
        fragments = sum(not item.destination.isEmpty() for item in self.scene)
        details = f"{self.image_path.name}  ·  导出尺寸 {size[0]} × {size[1]}  ·  镂空 {len(self.scene)} 个 / 碎片 {fragments} 个"
        if not self.settings.allow_overlap:
            details += "（禁止重合，空间不足时会减少数量）"
        self.statusBar().showMessage(details)

    def image_for_export(self):
        # 使用当前参数与同一随机种子，导出不触发重新随机。
        return render_hollow(self.source_image, self.settings)
