"""故障面板的选区状态、预设恢复、独立随机与高级区检查。"""
from pathlib import Path
import unittest
from unittest.mock import patch
from PySide6.QtCore import QCoreApplication,QPoint,QPointF,Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication
from piccraft.glitch.glitch_editor import GlitchEditor,PRESET_UI
from tests.test_glitch import sky_photo

APP=QApplication.instance() or QApplication([])


class GlitchPanelTests(unittest.TestCase):
    def setUp(self):
        self.editor=GlitchEditor(sky_photo(320,240),Path('sample.png'),4,'数码故障')

    def tearDown(self):
        self.editor.discard_and_close();self.editor.deleteLater();APP.processEvents()

    def test_region_controls_and_count(self):
        e=self.editor
        self.assertTrue(e.manual_controls.isHidden())
        self.assertIn('天空覆盖',e.selection_status.text())
        e.mode_combo.setCurrentIndex(1)
        self.assertFalse(e.manual_controls.isHidden())
        self.assertFalse(e.clear_button.isEnabled())
        e.add_selection_button.click()
        self.assertTrue(e.glitch_preview.manual_mode)
        e.glitch_preview.selections=[(.1,.2,.4,.3),(.6,.5,.2,.2)]
        e.selection_changed()
        self.assertIn('2 个区域',e.selection_status.text())
        self.assertTrue(e.clear_button.isEnabled())
        e.clear_button.click()
        self.assertEqual(e.settings['rects'],[])
        self.assertEqual(e.settings['mode'],'manual')
        self.assertEqual(e.image_for_export(),e.source_image)

    def test_reset_preserves_selection_protection_and_seed(self):
        e=self.editor;e.mode_combo.setCurrentIndex(1)
        e.glitch_preview.selections=[(.1,.2,.4,.3)];e.selection_changed()
        e._face_rects=[(.2,.2,.1,.1)];e.face_check.setChecked(True)
        e.preset_combo.setCurrentIndex(2)
        e.strength_slider.setValue(30);e.direction_combo.setCurrentIndex(2)
        e.noise_slider.setValue(55);e.rgb_slider.setValue(9)
        preserved={key:e.settings[key] for key in ('mode','rects','protect_face','face_rects','seed','preset')}
        e.reset_preset_button.click()
        self.assertTrue(all(e.settings[key]==value for key,value in preserved.items()))
        self.assertEqual(e.settings['strength'],.7)
        self.assertEqual(e.settings['direction'],'h')
        self.assertEqual(e.settings['noise'],PRESET_UI['vortex']['noise'])
        self.assertEqual(e.slider_labels['strength'][0].text(),'70%')
        self.assertEqual(e.slider_labels['noise'][0].text(),'12%')

    def test_random_buttons_change_only_current_style_seed(self):
        e=self.editor
        before=dict(e.settings);terminal=dict(e.terminal_settings)
        e.reroll_button.click()
        self.assertNotEqual(before['seed'],e.settings['seed'])
        self.assertEqual({k:v for k,v in before.items() if k!='seed'},
                         {k:v for k,v in e.settings.items() if k!='seed'})
        self.assertEqual(e.terminal_settings,terminal)
        glitch=dict(e.settings);e.style_combo.setCurrentIndex(1)
        e.terminal_panel.custom_edit.setPlainText('my custom text')
        before=dict(e.terminal_settings);e.reroll_button.click()
        self.assertEqual(e.settings,glitch)
        self.assertNotEqual(e.terminal_settings['seed'],before['seed'])
        self.assertEqual({k:v for k,v in before.items() if k!='seed'},
                         {k:v for k,v in e.terminal_settings.items() if k!='seed'})

    def test_advanced_visibility_and_unavailable_block_size(self):
        e=self.editor
        self.assertTrue(e.advanced_content.isHidden())
        e.advanced_toggle.click();self.assertFalse(e.advanced_content.isHidden())
        e.preset_combo.setCurrentIndex(1)
        self.assertTrue(e.block_row.isHidden())
        self.assertFalse(e.block_slider.isEnabled())
        e.preset_combo.setCurrentIndex(0)
        self.assertFalse(e.block_row.isHidden())
        e.style_combo.setCurrentIndex(1)
        panel=e.terminal_panel;self.assertTrue(panel.advanced_content.isHidden())
        before=dict(e.terminal_settings);panel.advanced_toggle.click()
        self.assertFalse(panel.advanced_content.isHidden())
        self.assertEqual(e.terminal_settings,before)
        self.assertEqual(panel.protect_check.text(),'避开画面中心')
        panel.pool_combo.setCurrentIndex(panel.pool_combo.findData('custom'))
        self.assertFalse(panel.mix_check.isEnabled())
        panel.custom_edit.setPlainText('hello')
        self.assertEqual(e.terminal_settings['custom'],'hello')

    def test_parameter_wheel_scrolls_without_changing_values(self):
        e=self.editor;e.show();APP.processEvents()
        e.parameters_scroll.verticalScrollBar().setValue(0)
        before=e.strength_slider.value()
        event=QWheelEvent(QPointF(5,5),QPointF(e.strength_slider.mapToGlobal(QPoint(5,5))),
                          QPoint(),QPoint(0,-120),Qt.MouseButton.NoButton,
                          Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
        QCoreApplication.sendEvent(e.strength_slider,event)
        self.assertEqual(e.strength_slider.value(),before)
        self.assertGreater(e.parameters_scroll.verticalScrollBar().value(),0)

    def test_face_failure_is_reported_and_can_retry(self):
        e=self.editor
        with patch('piccraft.glitch.glitch_editor.detect_faces',side_effect=[RuntimeError('模型未加载'),[(.2,.2,.1,.1)]]):
            e.face_check.setChecked(True)
            self.assertIn('检测不可用',e.face_status.text())
            e.face_check.setChecked(False);e.face_check.setChecked(True)
            self.assertIn('1 张人脸',e.face_status.text())
            self.assertIsNone(e._face_error)


if __name__=='__main__':unittest.main()
