"""背景拼贴滑块的真实鼠标点击、拖动与渲染提交回归。"""
from pathlib import Path
import unittest
from unittest.mock import patch

from PySide6.QtCore import QEvent,QPoint,QPointF,Qt
from PySide6.QtGui import QColor,QImage,QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QStyle,QStyleOptionSlider
from piccraft.collage.outline_editor import OutlineEditor
import piccraft.collage.ascii_assets as ascii_assets

APP=QApplication.instance() or QApplication([])


class BackgroundSliderTests(unittest.TestCase):
    def setUp(self):
        image=QImage(320,240,QImage.Format.Format_RGB32);image.fill(QColor('#5588bb'))
        with patch('piccraft.collage.segmentation.available',return_value=False):
            self.editor=OutlineEditor(image,Path('sample.png'),3,'背景拼贴')
        self.editor.show();QTest.qWait(50)
        self.slider=self.editor.scale_slider
        self.editor.parameters_scroll.ensureWidgetVisible(self.slider);QTest.qWait(30)
        self.editor.timer.stop()

    def tearDown(self):
        self.editor.discard_and_close();self.editor.deleteLater();APP.processEvents()

    def handle(self):
        option=QStyleOptionSlider();self.slider.initStyleOption(option)
        return self.slider.style().subControlRect(QStyle.ComplexControl.CC_Slider,option,
                                                   QStyle.SubControl.SC_SliderHandle,self.slider)

    def point(self,value):
        handle=self.handle()
        return QPoint(round((self.slider.width()-handle.width())*(value-1)/9+handle.width()/2),handle.center().y())

    def test_track_clicks_select_middle_values_repeatedly(self):
        for value in (3,7,4,8,5):
            QTest.mouseClick(self.slider,Qt.MouseButton.LeftButton,pos=self.point(value))
            self.assertEqual(self.slider.value(),value)
            self.assertEqual(self.editor.settings.pattern_scale,value)

    def test_repeated_drags_commit_only_on_release(self):
        for value in (3,7,4,9,5):
            old=self.slider.value()
            point=self.point(value)
            QTest.mousePress(self.slider,Qt.MouseButton.LeftButton,pos=self.handle().center())
            APP.sendEvent(self.slider,QMouseEvent(QEvent.Type.MouseMove,QPointF(point),
                          QPointF(self.slider.mapToGlobal(point)),Qt.MouseButton.NoButton,
                          Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier))
            self.assertEqual(self.editor.settings.pattern_scale,old)
            self.assertEqual(self.editor.scale_label.text(),str(value))
            QTest.mouseRelease(self.slider,Qt.MouseButton.LeftButton,pos=point)
            self.assertEqual(self.editor.settings.pattern_scale,value)
            QTest.qWait(120)

    def test_middle_sizes_change_rendered_patterns(self):
        self.editor.change_setting(patterns=(ascii_assets.pattern_names()[0],))
        outputs=[]
        for value in (3,5,7):
            QTest.mouseClick(self.slider,Qt.MouseButton.LeftButton,pos=self.point(value))
            QTest.qWait(130)
            outputs.append(self.editor.result_image.copy())
        self.assertNotEqual(outputs[0],outputs[1])
        self.assertNotEqual(outputs[1],outputs[2])


if __name__=='__main__':unittest.main()
