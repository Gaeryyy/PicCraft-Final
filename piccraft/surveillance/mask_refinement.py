"""独立的主体蒙版修正窗口：补回、擦除、逐笔撤销与原始选区恢复。"""
import cv2
import numpy as np
from PySide6.QtCore import QPointF,Qt,Signal
from PySide6.QtGui import QColor,QImage,QKeySequence,QPainter,QPen,QShortcut
from PySide6.QtWidgets import (QButtonGroup,QDialog,QDialogButtonBox,QHBoxLayout,QLabel,
                              QPushButton,QSlider,QVBoxLayout)
from piccraft.common.editor import ImagePreview


def mask_pixels(image,width,height):
    if image is None or image.isNull():return np.zeros((height,width),np.uint8)
    image=image.scaled(width,height,Qt.AspectRatioMode.IgnoreAspectRatio,Qt.TransformationMode.SmoothTransformation)
    image=image.convertToFormat(QImage.Format.Format_Grayscale8)
    return np.frombuffer(image.constBits(),np.uint8).reshape(height,image.bytesPerLine())[:,:width].copy()


class MaskDocument:
    def __init__(self,size,current=None,automatic=None):
        # 限制修正画布与撤销内存；与照片通过归一化坐标对应，导出时可无偏移缩放。
        factor=min(1.,1600/max(size.width(),size.height()))
        self.width=max(1,round(size.width()*factor));self.height=max(1,round(size.height()*factor))
        self.pixels=mask_pixels(current,self.width,self.height)
        self.automatic=mask_pixels(automatic,self.width,self.height)
        self.history=[];self.last=None

    def remember(self):
        self.history.append(self.pixels.copy());self.history=self.history[-12:]

    def begin(self,point,diameter,add):
        self.remember();self.last=point;self.stroke(point,diameter,add)

    def stroke(self,point,diameter,add):
        if self.last is None:return
        def pixel(p):return (round(p.x()*self.width),round(p.y()*self.height))
        radius=max(1,round(diameter*self.width/2))
        start,end=pixel(self.last),pixel(point)
        cv2.line(self.pixels,start,end,255 if add else 0,radius*2,cv2.LINE_AA)
        cv2.circle(self.pixels,end,radius,255 if add else 0,-1,cv2.LINE_AA)
        self.last=point

    def end(self):self.last=None

    def undo(self):
        if self.history:self.pixels=self.history.pop()
        self.end()

    def restore(self):
        self.remember();self.pixels=self.automatic.copy();self.end()

    def image(self):
        return QImage(self.pixels.data,self.width,self.height,self.width,QImage.Format.Format_Grayscale8).copy()


class MaskCanvas(ImagePreview):
    strokeFinished=Signal()
    panRequested=Signal()

    def __init__(self,image,document):
        super().__init__(image)
        self.document=document;self.mode='add';self.brush_size=36
        self._painting=False;self._cursor=None;self.refresh_overlay();self.set_tool('brush')

    def set_mode(self,mode):
        self.document.end();self._painting=False;self.mode=mode
        self.set_tool('pan' if mode=='pan' else 'brush')

    def normalized(self,point):
        pos=self.to_image(point)
        return QPointF(pos.x()/self.image.width(),pos.y()/self.image.height())

    def refresh_overlay(self):
        alpha=self.document.pixels
        rgba=np.zeros((*alpha.shape,4),np.uint8);rgba[:,:,1]=210;rgba[:,:,2]=255;rgba[:,:,3]=alpha//3
        self.overlay=QImage(rgba.data,self.document.width,self.document.height,self.document.width*4,QImage.Format.Format_RGBA8888).copy()
        self.update()

    def paintEvent(self,event):
        super().paintEvent(event)
        painter=QPainter(self);painter.setClipRect(self.viewport_rect())
        painter.drawImage(self.image_rect(),self.overlay)
        if self.mode!='pan' and self._cursor is not None and self.image_rect().contains(self._cursor):
            radius=self.brush_size*self.image_rect().width()/self.image.width()/2
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor('#111111'),3));painter.drawEllipse(self._cursor,radius,radius)
            painter.setPen(QPen(QColor('#ffffff'),1));painter.drawEllipse(self._cursor,radius,radius)

    def mousePressEvent(self,event):
        if self.mode=='pan':return super().mousePressEvent(event)
        if event.button()==Qt.MouseButton.LeftButton and self.viewport_rect().contains(event.position()) and self.image_rect().contains(event.position()):
            self.setFocus();self._painting=True;self._cursor=event.position()
            self.document.begin(self.normalized(event.position()),self.brush_size/self.image.width(),self.mode=='add')
            self.refresh_overlay();event.accept()

    def mouseMoveEvent(self,event):
        self._cursor=event.position()
        if self.mode=='pan':return super().mouseMoveEvent(event)
        if self._painting:
            self.document.stroke(self.normalized(event.position()),self.brush_size/self.image.width(),self.mode=='add')
            self.refresh_overlay()
        else:self.update()

    def mouseReleaseEvent(self,event):
        if self._painting and event.button()==Qt.MouseButton.LeftButton:
            self.document.stroke(self.normalized(event.position()),self.brush_size/self.image.width(),self.mode=='add')
            self.document.end();self._painting=False;self.refresh_overlay();self.strokeFinished.emit();event.accept()
        else:super().mouseReleaseEvent(event)

    def leaveEvent(self,event):
        self._cursor=None;self.update();super().leaveEvent(event)

    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Escape:
            self.set_mode('pan');self.panRequested.emit();event.accept()
        else:super().keyPressEvent(event)


class MaskRefinementDialog(QDialog):
    def __init__(self,image,current,automatic,parent=None):
        super().__init__(parent)
        self.setWindowTitle('修正主体选区');self.resize(1050,760)
        self.document=MaskDocument(image.size(),current,automatic)
        preview=image.scaled(1200,1200,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
        self.canvas=MaskCanvas(preview,self.document)
        root=QVBoxLayout(self)
        hint=QLabel('蓝绿色覆盖处为主体。补回漏选部分，擦除误选背景；修正按照片坐标保存，缩放不影响位置。')
        hint.setWordWrap(True);root.addWidget(hint)
        tools=QHBoxLayout();self.mode_group=QButtonGroup(self);self.mode_buttons={}
        for title,mode in (('补回主体','add'),('擦除误选','erase'),('移动画布','pan')):
            button=QPushButton(title);button.setCheckable(True);button.setChecked(mode=='add')
            button.clicked.connect(lambda checked=False,m=mode:self.canvas.set_mode(m))
            self.mode_group.addButton(button);self.mode_buttons[mode]=button;tools.addWidget(button)
        self.undo_button=QPushButton('撤销一笔');self.undo_button.clicked.connect(self.undo);tools.addWidget(self.undo_button)
        self.undo_button.setToolTip('撤销最近 12 次笔画或恢复操作；快捷键 Ctrl+Z。')
        self.restore_button=QPushButton('恢复识别选区');self.restore_button.clicked.connect(self.restore)
        self.restore_button.setToolTip('恢复到本次提取的自动选区；可用撤销恢复修正。未识别时恢复空选区。')
        tools.addWidget(self.restore_button);root.addLayout(tools)
        brush=QHBoxLayout();brush.addWidget(QLabel('笔刷大小（预览像素）'))
        self.brush_slider=QSlider(Qt.Orientation.Horizontal);self.brush_slider.setRange(4,180);self.brush_slider.setValue(36)
        self.brush_label=QLabel('36');brush.addWidget(self.brush_slider,1);brush.addWidget(self.brush_label)
        self.brush_slider.valueChanged.connect(self.set_brush_size);root.addLayout(brush)
        root.addWidget(self.canvas,1)
        self.coverage_label=QLabel();root.addWidget(self.coverage_label)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('应用修正')
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('取消')
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);root.addWidget(buttons)
        self.canvas.strokeFinished.connect(self.update_state)
        self.canvas.panRequested.connect(lambda:self.mode_buttons['pan'].setChecked(True))
        self.undo_shortcut=QShortcut(QKeySequence.StandardKey.Undo,self);self.undo_shortcut.activated.connect(self.undo)
        self.update_state()

    def set_brush_size(self,value):
        self.canvas.brush_size=value;self.brush_label.setText(str(value));self.canvas.update()

    def update_state(self):
        self.undo_button.setEnabled(bool(self.document.history))
        coverage=np.count_nonzero(self.document.pixels>127)/self.document.pixels.size
        self.coverage_label.setText(f'主体覆盖约 {coverage:.1%} · 支持右侧缩放；撤销快捷键 Ctrl+Z。取消会保留进入前的结果。')

    def undo(self):
        self.document.undo();self.canvas.refresh_overlay();self.update_state()

    def restore(self):
        self.document.restore();self.canvas.refresh_overlay();self.update_state()

    def result_mask(self):return self.document.image()
