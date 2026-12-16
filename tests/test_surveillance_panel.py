"""监控面板的选中状态、参数作用范围和条件显示回归。"""
import unittest
from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtGui import QColor,QImage
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionSlider
from piccraft.surveillance.surveillance import MonitorBox
from piccraft.surveillance.surveillance_editor import SurveillanceEditor

APP=QApplication.instance() or QApplication([])


class SurveillancePanelTests(unittest.TestCase):
    def setUp(self):
        image=QImage(400,300,QImage.Format.Format_RGB32);image.fill(QColor('#5588bb'))
        self.editor=SurveillanceEditor(image,'sample.png',2,'数码监控')
        self.editor.show();APP.processEvents()

    def tearDown(self):
        self.editor.discard_and_close();self.editor.deleteLater();APP.processEvents()

    def select_boxes(self):
        e=self.editor
        boxes=[MonitorBox(.1,.1,.2,.2,label='one'),MonitorBox(.6,.5,.2,.3,label='two')]
        e.monitor_preview.boxes.extend(boxes);e.monitor_preview.selected_id=boxes[0].id;e.sync_box_list()
        return boxes

    def test_empty_and_selected_frame_state(self):
        e=self.editor
        self.assertFalse(e.delete_button.isEnabled())
        self.assertFalse(e.label_edit.isEnabled())
        self.assertEqual(e.box_list.placeholderText(),'暂无监控框')
        boxes=self.select_boxes()
        self.assertTrue(e.label_edit.isEnabled())
        self.assertTrue(e.delete_button.isEnabled())
        e.label_edit.setPlainText('new label')
        self.assertEqual(boxes[0].label,'new label')
        self.assertEqual(boxes[1].label,'two')
        e.delete_button.click()
        self.assertEqual(e.monitor_preview.boxes,[boxes[1]])
        self.assertFalse(e.label_edit.isEnabled())
        self.assertEqual(e.box_list.placeholderText(),'请选择监控框')
        e.box_list.setCurrentIndex(0)
        self.assertTrue(e.label_edit.isEnabled())
        self.assertEqual(e.label_edit.toPlainText(),'two')

    def test_global_style_updates_color_swatch_without_changing_labels(self):
        e=self.editor;boxes=self.select_boxes()
        e.quick_color_buttons['绿'].click();e.width_slider.setValue(4);e.size_spin.setValue(14)
        self.assertEqual(e.settings['color'],'#19e63c')
        self.assertEqual(e.color_code.text(),'#19e63c')
        self.assertEqual(e.settings['line'],4)
        self.assertEqual(e.settings['font_size'],14)
        self.assertEqual([box.label for box in boxes],['one','two'])

    def test_magnifier_visibility_size_scope_and_global_reset(self):
        e=self.editor;first,second=self.select_boxes()
        self.assertTrue(e.decoration_content.isHidden())
        e.decoration_toggle.click();self.assertFalse(e.decoration_content.isHidden())
        e.magnifier_slider.setValue(40)
        self.assertEqual(first.zoom_size,.4);self.assertIsNone(second.zoom_size)
        self.assertIsNone(first.zoom_x);self.assertIsNone(first.zoom_y)
        e.magnifier_check.setChecked(False)
        self.assertTrue(e.magnifier_controls.isHidden())
        self.assertFalse(e.magnifier_slider.isEnabled())
        self.assertEqual(first.zoom_size,.4)
        e.magnifier_check.setChecked(True)
        self.assertFalse(e.magnifier_controls.isHidden())
        self.assertEqual(e.magnifier_value.text(),'40%')
        first.zoom_x=.2;second.zoom_x=.5;second.zoom_size=.3
        e.reset_zoom_button.click()
        for box in (first,second):self.assertIsNone(box.zoom_x);self.assertIsNone(box.zoom_size)

    def test_drag_size_after_deselect_and_delete(self):
        e = self.editor
        e.decoration_toggle.click()
        slider = e.magnifier_slider
        self.assertFalse(slider.isEnabled())
        first, second = self.select_boxes()
        e.magnifier_target.setCurrentIndex(1)
        self.assertIs(e.selected_box(), second)
        e.monitor_preview.selected_id = None
        e.sync_box_list()
        self.assertTrue(slider.isEnabled())
        self.assertEqual(e.magnifier_target.currentData(), second.id)
        APP.processEvents()
        e.parameters_scroll.ensureWidgetVisible(slider)
        option = QStyleOptionSlider()
        slider.initStyleOption(option)
        handle = slider.style().subControlRect(QStyle.ComplexControl.CC_Slider, option,
                                              QStyle.SubControl.SC_SliderHandle, slider)
        QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=handle.center())
        right = QPoint(slider.width()-10, handle.center().y())
        QTest.mouseMove(slider, right)
        self.assertGreater(second.zoom_size, .7)
        self.assertIn("实际显示", e.magnifier_hint.text())
        left = QPoint(slider.width()//5, right.y())
        QTest.mouseMove(slider, left)
        QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=left)
        self.assertLess(second.zoom_size, .3)
        self.assertIsNone(first.zoom_size)
        e.box_list.setCurrentIndex(1)
        e.delete_button.click()
        self.assertIs(e.magnifier_box(), first)
        slider.setValue(35)
        self.assertEqual(first.zoom_size, .35)

    def test_subject_controls_are_independent_and_keep_settings_when_hidden(self):
        e=self.editor;boxes=self.select_boxes()
        self.assertTrue(e.subject_content.isHidden())
        e.invert_check.setChecked(True)
        self.assertFalse(e.subject_content.isHidden())
        self.assertFalse(e.extract_button.isEnabled())
        e.monitor_preview.subject_rects.append(QRectF(.2,.15,.6,.7));e.subject_box_changed()
        self.assertTrue(e.extract_button.isEnabled())
        e.block_slider.setValue(30);e.subject_button.click()
        self.assertTrue(e.monitor_preview.subject_mode)
        e.invert_check.setChecked(False)
        self.assertFalse(e.monitor_preview.subject_mode)
        self.assertTrue(e.subject_content.isHidden())
        self.assertEqual(e.settings['block'],30)
        e.invert_check.setChecked(True);e.clear_subject_button.click()
        self.assertEqual(e.monitor_preview.boxes,boxes)
        self.assertFalse(e.extract_button.isEnabled())

    def test_late_extraction_does_not_reenable_disabled_effect(self):
        e=self.editor
        e.invert_check.setChecked(True)
        e.monitor_preview.subject_rects.append(QRectF(.2,.15,.6,.7))
        e.subject_box_changed()
        e._subject_request=e._subject_signature(e.monitor_preview.subject_rects)
        e.invert_check.setChecked(False)
        mask=QImage(400,300,QImage.Format.Format_Grayscale8);mask.fill(255)
        e._subject_extracted((mask,0))
        self.assertFalse(e.invert_check.isChecked())
        self.assertFalse(e.settings['invert'])
        self.assertTrue(e.subject_content.isHidden())
        self.assertEqual(e.settings['subject_mask'],mask)


if __name__=='__main__':unittest.main()
