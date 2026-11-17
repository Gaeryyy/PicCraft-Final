"""终端美学的参数面板。"""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QHBoxLayout, QLabel, QPlainTextEdit,
    QPushButton, QSlider, QVBoxLayout, QWidget, QLayout, QGroupBox, QToolButton,
)

from piccraft.glitch.terminal import CODE_COLORS, CODE_POOL_LABELS, FILTER_PRESETS, LAYOUTS


class TerminalControls(QWidget):
    changed = Signal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        root = QVBoxLayout(self)
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        root.setSpacing(16)
        self.parameter_sections=[]
        def section(title):
            box=QGroupBox(title);layout=QVBoxLayout(box)
            layout.setContentsMargins(14,20,14,14);layout.setSpacing(12)
            root.addWidget(box);self.parameter_sections.append(box);return layout
        def hint(layout,text):
            label=QLabel(text);label.setWordWrap(True);label.setObjectName("muted");layout.addWidget(label)
        # 内容在前，让用户先决定画面里出现什么文字。
        content=section("1 · 文字内容")
        self.pool_combo=self._combo(content,"内容来源",[(key,label) for key,label in CODE_POOL_LABELS.items()],settings.get("pool","js"))
        content.addWidget(QLabel("自定义文字（每行一条）"))
        self.custom_edit=QPlainTextEdit();self.custom_edit.setPlaceholderText("输入自定义代码或文字，每行一条")
        self.custom_edit.setFixedHeight(76);self.custom_edit.setPlainText(settings.get("custom",""));content.addWidget(self.custom_edit)
        self.mix_check=self._check(content,"与内置代码混排（自定义优先）","mix")
        self.mix_check.setToolTip("选择“仅自定义”时不使用内置代码，混排选项不参与效果。")
        # 基础排版，明确中心避让不是人物识别。
        typography=section("2 · 文字排版")
        self.layout_combo=self._combo(typography,"排版方式",[(key,label) for key,label in LAYOUTS.items()],settings.get("layout","bands"))
        self.density_slider=self._slider(typography,"文字密度","density",4,80)
        self.size_slider=self._slider(typography,"字体大小","size",9,48)
        self.font_combo=self._combo(typography,"字体类型",[("mono","等宽字"),("terminal","终端字"),("serif","衬线（复古）")],settings.get("font","mono"))
        self.bold_check=self._check(typography,"加粗","bold")
        self.protect_check=self._check(typography,"避开画面中心","protect")
        self.protect_check.setToolTip("减少固定中心区域的文字覆盖；不使用人脸或人体检测。")
        hint(typography,"中心避让按固定区域计算，不会自动跟随人物。")
        self.reroll_button=QPushButton("重新随机排布与故障")
        self.reroll_button.setToolTip("只刷新随机形态，保留文字内容、排版参数及配色。")
        typography.addWidget(self.reroll_button)
        # 配色分别注明作用于照片或文字。
        palette=section("3 · 画面与文字配色")
        self._title(palette,"照片滤镜")
        hint(palette,"以下设置改变底图色调，不改变叠加文字的颜色。")
        self.filter_combo=self._combo(palette,"照片滤镜",[(index,name) for index,(name,_,_) in enumerate(FILTER_PRESETS)]+[(len(FILTER_PRESETS),"自定义")],min(int(settings.get("filter",0)),len(FILTER_PRESETS)))
        self.mix_slider=self._slider(palette,"滤镜强度","filter_mix",0,100,5)
        self.dark_button=QPushButton();self.light_button=QPushButton()
        self._color_row(palette,"暗部 / 亮部",self.dark_button,self.light_button)
        self._title(palette,"文字配色")
        self.color_combo=self._combo(palette,"文字配色",[(index,name) for index,(name,_,_) in enumerate(CODE_COLORS)]+[(len(CODE_COLORS),"自定义")],min(int(settings.get("color",0)),len(CODE_COLORS)))
        self.c1_button=QPushButton();self.c2_button=QPushButton()
        self._color_row(palette,"主色 / 副色",self.c1_button,self.c2_button)
        self.opacity_slider=self._slider(palette,"文字不透明度","opacity",20,100)
        # 高级细节折叠，保留全部原有参数。
        self.advanced_toggle=QToolButton();self.advanced_toggle.setText("4 · 高级细节")
        self.advanced_toggle.setCheckable(True);self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        root.addWidget(self.advanced_toggle)
        self.advanced_content=QWidget();advanced=QVBoxLayout(self.advanced_content)
        advanced.setContentsMargins(14,0,14,8);advanced.setSpacing(12)
        advanced.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.curve_slider=self._slider(advanced,"文字弧度","curve",0,100,5)
        self.glow_slider=self._slider(advanced,"文字发光","glow",0,100)
        self.blur_slider=self._slider(advanced,"文字模糊","blur",0,100)
        self._title(advanced,"故障叠加")
        self.rgb_slider=self._slider(advanced,"彩色错位","rgb",0,100)
        self.scan_slider=self._slider(advanced,"扫描线强度","scan",0,100)
        self.char_slider=self._slider(advanced,"字符乱码","char",0,100)
        self.heavy_type_combo=self._combo(advanced,"撕裂类型",[("datamosh","水平垂直"),("blocks","方块")],settings.get("heavy_type","datamosh"))
        self.heavy_slider=self._slider(advanced,"撕裂强度","heavy",0,100)
        root.addWidget(self.advanced_content);self.advanced_content.hide()
        self.advanced_toggle.toggled.connect(self.toggle_advanced)
        hint(root,"导出按原图尺寸重绘；切换风格会保留文字和参数。")
        self._update_color_buttons()
        self._connect()
        self.mix_check.setEnabled(self.pool_combo.currentData()!="custom")

    def toggle_advanced(self,expanded):
        self.advanced_content.setVisible(expanded)
        self.advanced_toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.layout().activate();self.updateGeometry()

    def _title(self, layout, text):
        label = QLabel(text)
        label.setObjectName("sectionTitle")
        layout.addWidget(label)

    def _slider(self, layout, label, key, minimum, maximum, step=1):
        row = QHBoxLayout()
        name = QLabel(label)
        name.setFixedWidth(92)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setAccessibleName(label)
        slider.setSingleStep(step)
        slider.setPageStep(step)
        slider.setValue(int(self.settings.get(key, minimum)))
        slider._suffix = "%" if key in ("filter_mix","opacity") else ""
        value = QLabel(f"{slider.value()}{slider._suffix}")
        value.setMinimumWidth(45)
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(name)
        row.addWidget(slider, 1)
        row.addWidget(value)
        layout.addLayout(row)
        slider._value_label = value
        return slider

    def _combo(self, layout, label, items, current):
        row = QHBoxLayout()
        name = QLabel(label)
        name.setFixedWidth(92)
        combo = QComboBox()
        for key, text in items:
            combo.addItem(text, key)
        index = combo.findData(current)
        combo.setCurrentIndex(max(0, index))
        row.addWidget(name)
        row.addWidget(combo, 1)
        layout.addLayout(row)
        return combo

    def _check(self, layout, label, key):
        check = QCheckBox(label)
        check.setChecked(bool(self.settings.get(key, False)))
        layout.addWidget(check)
        return check

    def _color_row(self, layout, label, first, second):
        row = QHBoxLayout()
        name = QLabel(label)
        name.setFixedWidth(92)
        row.addWidget(name)
        for button in (first, second):
            button.setMinimumHeight(30)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(button, 1)
        layout.addLayout(row)

    def _update_color_buttons(self):
        for button, key in ((self.dark_button, "dark"), (self.light_button, "light"),
                            (self.c1_button, "c1"), (self.c2_button, "c2")):
            color = QColor(self.settings.get(key, "#000000"))
            text = "#ffffff" if color.lightness() < 140 else "#111111"
            role={"dark":"暗部","light":"亮部","c1":"主色","c2":"副色"}[key]
            button.setText(f"{role} {color.name().upper()}")
            button.setStyleSheet(
                f"QPushButton {{ background: {color.name()}; color: {text}; "
                f"border: 1px solid #c8ced7; border-radius: 5px; }}")

    def _connect(self):
        for slider, key in ((self.density_slider, "density"), (self.size_slider, "size"),
                            (self.curve_slider, "curve"), (self.mix_slider, "filter_mix"),
                            (self.opacity_slider, "opacity"), (self.glow_slider, "glow"),
                            (self.blur_slider, "blur"), (self.rgb_slider, "rgb"),
                            (self.scan_slider, "scan"), (self.char_slider, "char"),
                            (self.heavy_slider, "heavy")):
            slider.valueChanged.connect(
                lambda value, widget=slider, name=key: self._set_number(widget, name, value))
        for combo, key in ((self.layout_combo, "layout"), (self.font_combo, "font"),
                           (self.pool_combo, "pool"),
                           (self.heavy_type_combo, "heavy_type")):
            combo.currentIndexChanged.connect(
                lambda _index, widget=combo, name=key:
                self._set_choice(widget, name))
        self.filter_combo.currentIndexChanged.connect(self._filter_changed)
        self.color_combo.currentIndexChanged.connect(self._color_changed)
        self.bold_check.toggled.connect(
            lambda value: self._set_flag("bold", value))
        self.protect_check.toggled.connect(
            lambda value: self._set_flag("protect", value))
        self.mix_check.toggled.connect(
            lambda value: self._set_flag("mix", value))
        self.custom_edit.textChanged.connect(self._custom_changed)
        self.dark_button.clicked.connect(lambda: self._pick_color("dark"))
        self.light_button.clicked.connect(lambda: self._pick_color("light"))
        self.c1_button.clicked.connect(lambda: self._pick_color("c1"))
        self.c2_button.clicked.connect(lambda: self._pick_color("c2"))

    def _set_number(self, slider, key, value):
        self.settings[key] = value
        slider._value_label.setText(f"{value}{slider._suffix}")
        self.changed.emit()

    def _set_choice(self, combo, key):
        self.settings[key] = combo.currentData()
        if key=="pool":self.mix_check.setEnabled(combo.currentData()!="custom")
        self.changed.emit()

    def _set_flag(self, key, value):
        self.settings[key] = value
        self.changed.emit()

    def _filter_changed(self):
        index = self.filter_combo.currentIndex()
        self.settings["filter"] = index
        if index < len(FILTER_PRESETS):
            _, dark, light = FILTER_PRESETS[index]
            self.settings["dark"], self.settings["light"] = dark, light
            mix = self.settings.get("filter_mix", 0)
            if index == 0:
                mix = 0
            elif mix == 0:
                mix = 20
            self.settings["filter_mix"] = mix
            blocker = QSignalBlocker(self.mix_slider)
            self.mix_slider.setValue(mix)
            del blocker
            self.mix_slider._value_label.setText(f"{mix}%")
            self._update_color_buttons()
        self.changed.emit()

    def _color_changed(self):
        index = self.color_combo.currentIndex()
        self.settings["color"] = index
        if index < len(CODE_COLORS):
            _, c1, c2 = CODE_COLORS[index]
            self.settings["c1"], self.settings["c2"] = c1, c2
            self._update_color_buttons()
        self.changed.emit()

    def _pick_color(self, key):
        color = QColorDialog.getColor(QColor(self.settings.get(key, "#000000")), self,
                                      "选择颜色")
        if not color.isValid():
            return
        self.settings[key] = color.name()
        combo = self.filter_combo if key in ("dark", "light") else self.color_combo
        blocker = QSignalBlocker(combo)
        combo.setCurrentIndex(combo.count()-1)
        del blocker
        self._update_color_buttons()
        self.changed.emit()

    def _custom_changed(self):
        self.settings["custom"] = self.custom_edit.toPlainText()
        self.changed.emit()
