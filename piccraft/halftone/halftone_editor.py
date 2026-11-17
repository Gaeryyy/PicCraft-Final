"""三种 Paper 图像滤镜：独立参数、共用本地 WebGL 与 Qt 预览。"""

from pathlib import Path
from PySide6.QtCore import Qt,QTimer,Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget,QFrame,QGridLayout,QVBoxLayout,QHBoxLayout,QLabel,
                              QComboBox,QSlider,QCheckBox,QPushButton,QColorDialog,
                              QScrollArea,QFileDialog,QMessageBox,QGroupBox,QToolButton,QLayout)
from piccraft.common.editor import EditorWindow
from piccraft.halftone.halftone_renderer import HalftoneRenderer,image_data_url
from piccraft.common.parameter_scroll import handle_parameter_wheel
from piccraft.halftone.paper_filters import FILTERS
from piccraft.common.palette import image_palette,recommend_filter_palette,random_ink_concentrations


class FilterPanel(QWidget):
    changed=Signal()

    def __init__(self,config):
        super().__init__()
        self.config=config;self.sliders={};self.combos={};self.checks={};self.colors={};self.color_buttons={}
        self.control_rows={};self.color_rows={};self.color_swatches={};self.color_codes={}
        self._updating=False
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(16)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.basic_group=QGroupBox('1 · 基础效果');basic=QVBoxLayout(self.basic_group)
        basic.setContentsMargins(14,20,14,14);basic.setSpacing(12);layout.addWidget(self.basic_group)
        self.palette_group=QGroupBox('2 · 配色');palette=QVBoxLayout(self.palette_group)
        palette.setContentsMargins(14,20,14,14);palette.setSpacing(12);layout.addWidget(self.palette_group)
        self.advanced_toggle=QToolButton();self.advanced_toggle.setText('3 · 高级细节')
        self.advanced_toggle.setCheckable(True);self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        layout.addWidget(self.advanced_toggle)
        self.advanced_content=QWidget();advanced=QVBoxLayout(self.advanced_content)
        advanced.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        advanced.setContentsMargins(14,0,14,8);advanced.setSpacing(12)
        layout.addWidget(self.advanced_content);self.advanced_content.hide()
        self.advanced_toggle.toggled.connect(self.toggle_advanced)

        for key,title,choices,default in config.get('combos',[]):
            combo=QComboBox()
            for label,value in choices:combo.addItem(label,value)
            combo.setCurrentIndex(combo.findData(default))
            combo.currentIndexChanged.connect(self.notify_change)
            self.combos[key]=combo
            self.control_rows[key]=self.control_row(title,combo)
        for key,title,minimum,maximum,default,divisor in config.get('sliders',[]):
            slider=QSlider(Qt.Orientation.Horizontal);slider.setRange(minimum,maximum);slider.setValue(default)
            slider.setAccessibleName(title);self.sliders[key]=slider
            number=QLabel();number.setMinimumWidth(55)
            def update_number(value,n=number,d=divisor,k=key):
                n.setText(f'{value}%' if k.startswith('ink_') else f'{value}°' if k=='u_angle' else f'{value/d:g}')
            update_number(default)
            slider.valueChanged.connect(update_number);slider.valueChanged.connect(self.notify_change)
            row=self.control_row(title,slider,number)
            tip=config.get('tips',{}).get(key)
            if tip:
                row.setToolTip(tip);slider.setToolTip(tip)
            self.control_rows[key]=row
        for key,title in config.get('checks',[]):
            check=QCheckBox(title);check.toggled.connect(self.notify_change);self.checks[key]=check
            if key=='u_originalColors':
                check.setParent(self);check.hide()  # 保留统一参数接口，用户使用配色方式选择器。
            else:self.control_rows[key]=check

        for key in config['basic']:basic.addWidget(self.control_rows[key])
        if config.get('basic_hint'):
            hint=QLabel(config['basic_hint']);hint.setWordWrap(True);hint.setObjectName('muted');basic.addWidget(hint)
        for key,row in self.control_rows.items():
            if key in config['basic']:continue
            if key.startswith('ink_'):palette.addWidget(row)
            else:advanced.addWidget(row)

        if 'u_originalColors' in self.checks:
            self.color_mode_combo=QComboBox()
            self.color_mode_combo.addItem('双色配色',False);self.color_mode_combo.addItem('原图配色',True)
            self.color_mode_combo.currentIndexChanged.connect(
                lambda _:self.checks['u_originalColors'].setChecked(self.color_mode_combo.currentData()))
            self.checks['u_originalColors'].toggled.connect(self.sync_color_mode)
            palette.addWidget(self.control_row('配色方式',self.color_mode_combo))
        if config.get('hint'):
            hint=QLabel(config['hint']);hint.setWordWrap(True);hint.setObjectName('muted');palette.addWidget(hint)
        self.mood_button=QPushButton();palette.addWidget(self.mood_button)
        self.mood_hint=QLabel();self.mood_hint.setWordWrap(True);self.mood_hint.setObjectName('muted')
        palette.addWidget(self.mood_hint)
        for key,title,default in config.get('colors',[]):
            self.colors[key]=default
            row=QWidget();line=QHBoxLayout(row);line.setContentsMargins(0,0,0,0)
            label=QLabel(title);label.setMinimumWidth(90);line.addWidget(label)
            swatch=QLabel();swatch.setFixedSize(28,24);self.color_swatches[key]=swatch;line.addWidget(swatch)
            code=QLabel();code.setObjectName('muted');code.setMinimumWidth(95);self.color_codes[key]=code;line.addWidget(code)
            button=QPushButton('选色…');self.color_buttons[key]=button
            button.clicked.connect(lambda checked=False,k=key,t=title:self.choose_color(k,t))
            line.addWidget(button);line.addStretch();palette.addWidget(row);self.color_rows[key]=row
        self.initial_colors=dict(self.colors)
        self.refresh_controls()

    @staticmethod
    def control_row(title,control,number=None):
        row=QWidget();line=QHBoxLayout(row);line.setContentsMargins(0,0,0,0)
        label=QLabel(title);label.setMinimumWidth(100);line.addWidget(label);line.addWidget(control,1)
        if number is not None:line.addWidget(number)
        return row

    def toggle_advanced(self,expanded):
        self.advanced_content.setVisible(expanded)
        self.advanced_toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.layout().activate();self.updateGeometry()

    def notify_change(self,*_):
        self.refresh_controls()
        if not self._updating:self.changed.emit()

    def sync_color_mode(self,original):
        combo=self.color_mode_combo;combo.blockSignals(True)
        combo.setCurrentIndex(combo.findData(original));combo.blockSignals(False)
        self.refresh_controls()

    def refresh_controls(self):
        original=self.checks.get('u_originalColors')
        original=bool(original and original.isChecked())
        if 'u_colorFront' in self.color_rows:
            self.color_rows['u_colorFront'].setVisible(not original)
            self.color_buttons['u_colorFront'].setEnabled(not original)
        if 'u_grainSize' in self.sliders:
            enabled=any(self.sliders[key].value()>0 for key in ('u_grainMixer','u_grainOverlay'))
            self.control_rows['u_grainSize'].setEnabled(enabled)
            self.sliders['u_grainSize'].setToolTip('先增加颗粒强度，再调整颗粒大小。' if not enabled else '')
        for key,value in self.colors.items():
            if key not in self.color_swatches:continue
            color=QColor(value)
            self.color_swatches[key].setStyleSheet(
                f'background:rgba({color.red()},{color.green()},{color.blue()},{color.alpha()});border:1px solid #b8bec8;border-radius:3px;')
            self.color_codes[key].setText(value)
        if self.config.get('fixed_colors'):
            self.mood_button.setText('随机色调')
            self.mood_hint.setText('随机调整四色浓度，尝试冷暖或不同偏色；纸张颜色保持不变，可继续微调浓度。')
        elif original:
            self.mood_button.setText('随机背景色')
            self.mood_hint.setText('网点使用照片原色；随机按钮只改变背景颜色。')
        else:
            self.mood_button.setText('氛围随机选色')
            self.mood_hint.setText('按照片主色推荐整套配色，可随机刷新，也可分别选色。')
        self.mood_button.setToolTip(self.mood_hint.text())

    def choose_color(self,key,title):
        color=QColorDialog.getColor(QColor(self.colors[key]),self,title,
                                    QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if color.isValid():
            value=color.name(QColor.NameFormat.HexArgb) if color.alpha()<255 else color.name()
            self.apply_colors({key:value})

    def apply_colors(self,colors,notify=True):
        for key,value in colors.items():
            if key in self.colors:self.colors[key]=value
        self.refresh_controls()
        if notify and not self._updating:self.changed.emit()

    def reset_defaults(self):
        self._updating=True
        try:
            for key,_,_,_,default,_ in self.config.get('sliders',[]):self.sliders[key].setValue(default)
            for key,_,_,default in self.config.get('combos',[]):self.combos[key].setCurrentIndex(self.combos[key].findData(default))
            for check in self.checks.values():check.setChecked(False)
            self.apply_colors(self.initial_colors,notify=False)
            self.refresh_controls()
        finally:self._updating=False
        self.changed.emit()

    def uniforms(self):
        result={key:combo.currentData() for key,combo in self.combos.items()}
        for key,_,_,_,_,divisor in self.config.get('sliders',[]):result[key]=self.sliders[key].value()/divisor
        result.update({key:check.isChecked() for key,check in self.checks.items()})
        for key,value in {**self.colors,**self.config.get('fixed_colors',{})}.items():
            color=QColor(value);result[key]=[color.redF(),color.greenF(),color.blueF(),color.alphaF()]
        if self.config.get('fixed_colors'):
            for channel in 'CMYK':
                result[f'u_color{channel}'][3]=result.pop(f'ink_{channel}')
                result[f'u_flood{channel}']=0.
                result[f'u_gain{channel}']=0.
        return result


class HalftoneEditor(EditorWindow):
    def __init__(self,image,image_path,mode_index,mode_name,parent=None):
        super().__init__(image,image_path,mode_index,mode_name,parent)
        self.source_image=image.copy()
        self.preview_source=image.scaled(1000,1000,Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation) if max(image.width(),image.height())>1000 else image
        self.preview_url=image_data_url(self.preview_source);self.original_url=None
        self.photo_palette=image_palette(self.preview_source)
        self.revision=0;self.preview_revision=-1;self.exporting=False
        self.export_button.setEnabled(False)
        self.note.setWordWrap(True);self.note.setText('正在初始化本地图像滤镜…')
        root=self.centralWidget().layout();root.removeWidget(self.parameters_panel)
        self.parameters_panel.hide();self.parameters_panel.deleteLater()
        panel=QFrame();panel.setObjectName('panel');self.parameters_panel=panel
        layout=QVBoxLayout(panel);layout.setContentsMargins(18,14,18,14);layout.setSpacing(14)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        selector=QHBoxLayout();selector.addWidget(QLabel('滤镜类型'))
        self.filter_combo=QComboBox()
        self.filter_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.filter_combo.setMinimumContentsLength(15)
        for key,config in FILTERS.items():self.filter_combo.addItem(config['name'],key)
        selector.addWidget(self.filter_combo,1)
        self.reset_button=QPushButton('恢复当前滤镜')
        self.reset_button.setToolTip('恢复当前滤镜的参数与首次进入时的配色，不影响其他滤镜。')
        self.reset_button.clicked.connect(self.reset_current_filter)
        selector.addWidget(self.reset_button);layout.addLayout(selector)
        reset_hint=QLabel('恢复当前滤镜：恢复参数与初始配色，不影响其他滤镜。')
        reset_hint.setWordWrap(True);reset_hint.setObjectName('muted');layout.addWidget(reset_hint)
        self.panels={}
        for key,config in FILTERS.items():
            controls=FilterPanel(config)
            controls.apply_colors(recommend_filter_palette(self.photo_palette,key),notify=False)
            controls.initial_colors=dict(controls.colors)
            controls.changed.connect(self.schedule_preview)
            controls.mood_button.clicked.connect(self.randomize_mood)
            self.panels[key]=controls;layout.addWidget(controls);controls.setVisible(key=='dots')
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(panel);scroll.setMinimumHeight(230);scroll.setMaximumHeight(320)
        self.parameters_scroll=scroll;root.addWidget(scroll)
        for control in [panel]+panel.findChildren(QWidget):control.installEventFilter(self)
        for combo in panel.findChildren(QComboBox):
            for widget in (combo.view(),combo.view().viewport(),combo.view().window()):widget.installEventFilter(self)
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.setInterval(160)
        self.timer.timeout.connect(self.render_preview)
        self.filter_combo.currentIndexChanged.connect(self.change_filter)
        self.set_control_aliases()
        self.renderer=HalftoneRenderer(self)
        self.render_preview()

    def eventFilter(self,watched,event):
        if hasattr(self,'parameters_scroll') and handle_parameter_wheel(self.parameters_scroll,watched,event):return True
        return super().eventFilter(watched,event)

    def set_control_aliases(self):
        controls=self.panels[self.filter_combo.currentData()]
        self.mood_button=controls.mood_button;self.mood_hint=controls.mood_hint
        self.sliders=controls.sliders
        self.type_combo=controls.combos.get('u_type',controls.combos.get('u_shape'))
        self.grid_combo=self.panels['dots'].combos['u_grid']
        self.original_check=self.panels['dots'].checks['u_originalColors']
        self.front_button=self.panels['dots'].color_buttons['u_colorFront']

    def change_filter(self,*args):
        selected=self.filter_combo.currentData()
        for key,controls in self.panels.items():controls.setVisible(key==selected)
        self.set_control_aliases();self.schedule_preview()

    def uniforms(self):
        return self.panels[self.filter_combo.currentData()].uniforms()

    def randomize_mood(self):
        key=self.filter_combo.currentData();panel=self.panels[key]
        if key=='cmyk':
            previous={name:panel.sliders[name].value() for name in ('ink_C','ink_M','ink_Y','ink_K')}
            for name,value in random_ink_concentrations(previous).items():
                panel.sliders[name].setValue(value)
            return
        colors=recommend_filter_palette(self.photo_palette,key,previous=panel.colors)
        if key=='dots' and panel.checks['u_originalColors'].isChecked():
            colors={'u_colorBack':colors['u_colorBack']}
        panel.apply_colors(colors)

    def reset_current_filter(self):
        self.panels[self.filter_combo.currentData()].reset_defaults()

    def schedule_preview(self,*args):
        self.revision+=1;self.timer.start()

    def render_preview(self):
        revision=self.revision;shader=self.filter_combo.currentData()
        def complete(image,error):
            if revision!=self.revision:return
            if error:
                self.note.setText('滤镜预览失败：'+error);self.export_button.setEnabled(False);return
            self.result_image=image;self.preview.image=image;self.preview.update();self.preview_revision=revision
            self.export_button.setEnabled(not self.exporting)
            self.note.setText(FILTERS[shader]['name']+' · 调整参数实时预览；右侧 + / − 缩放，拖拽平移。')
            self.statusBar().showMessage(f'预览 {image.width()} × {image.height()} · 导出 {self.source_image.width()} × {self.source_image.height()}')
        self.renderer.submit('preview',self.preview_url,self.preview_source.width(),self.preview_source.height(),
                             self.uniforms(),complete,preview=True,shader=shader,reference_width=self.preview_source.width())

    def export_image(self):
        if self.exporting:return
        shader=self.filter_combo.currentData()
        path,kind=QFileDialog.getSaveFileName(self,'导出滤镜图片',str(self.image_path.with_name(f'{self.image_path.stem}_{shader}.png')),
                                           'PNG 图片 (*.png);;JPEG 图片 (*.jpg *.jpeg)')
        if not path:return
        destination=Path(path)
        if not destination.suffix:destination=destination.with_suffix('.jpg' if 'JPEG' in kind else '.png')
        if destination.suffix.lower() not in ('.png','.jpg','.jpeg'):
            QMessageBox.warning(self,'无法导出','请选择 PNG 或 JPEG 格式。');return
        if self.original_url is None:self.original_url=image_data_url(self.source_image)
        self.exporting=True;self.export_button.setEnabled(False);self.parameters_panel.setEnabled(False)
        self.note.setText('正在按原始分辨率导出…')
        def complete(image,error):
            self.exporting=False;self.parameters_panel.setEnabled(True);self.export_button.setEnabled(True)
            if error:self.note.setText('导出失败：'+error);return
            if self.save_export_image(image,destination):self.note.setText('导出完成，可继续调整参数。')
        self.renderer.submit('original',self.original_url,self.source_image.width(),self.source_image.height(),
                             self.uniforms(),complete,shader=shader,reference_width=self.preview_source.width())

    def closeEvent(self,event):
        self.timer.stop();self.renderer.shutdown();super().closeEvent(event)
