"""镂空面板的条件选项、明确随机操作与局部工具回归。"""
from pathlib import Path
import unittest
from unittest.mock import patch

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor,QImage
from PySide6.QtWidgets import QApplication
from piccraft.hollow.hollow_editor import HollowEditor, default_panel
from piccraft.hollow.hollow import render_hollow
from piccraft.hollow.icon_shapes import asset_names,is_readable_shape

APP=QApplication.instance() or QApplication([])


class HollowPanelTests(unittest.TestCase):
    def setUp(self):
        image=QImage(400,300,QImage.Format.Format_RGB32);image.fill(QColor('#aaccee'))
        self.editor=HollowEditor(image,Path('sample.png'),0,'镂空拼接')
        self.editor.show();APP.processEvents()

    def tearDown(self):
        self.editor.timer.stop();self.editor.discard_and_close();self.editor.deleteLater();APP.processEvents()

    def test_initial_panel_matches_photo(self):
        e = self.editor
        self.assertEqual((e.settings.side, e.settings.ratio), ("下", 33))
        self.assertEqual(e.ratio_slider.value(), 33)
        self.assertTrue(e.side_buttons["下"].isChecked())
        self.assertIn(e.settings.color, e.recommended_colors)
        self.assertEqual(e.image_for_export().height(), 399)
        self.assertEqual(default_panel(400, 600), ("右", 50))
        self.assertEqual(default_panel(400, 400), ("右", 100))
        self.assertEqual(default_panel(410, 400), ("下", 30))
        self.assertEqual(default_panel(300, 900), ("右", 100))

    def test_manual_pair_updates_on_shape_switch_and_after_undo(self):
        e = self.editor
        e.restore_panel()
        e.change_setting(count=0)
        e.shape_combo.setCurrentText("圆点")
        e.begin_add()
        e.accept_rectangle(QRectF(50, 50, 100, 80))
        e.render_preview()
        first, = e.scene
        rect = e.settings.manual[0].rect
        e.shape_combo.setCurrentText("星星")
        star, = e.scene
        self.assertEqual(first.key, star.key)
        self.assertNotEqual(first.source, star.source)
        self.assertNotEqual(first.destination, star.destination)
        self.assertEqual(rect, e.settings.manual[0].rect)
        self.assertEqual(e.preview.image, render_hollow(e.preview_source, e.settings))
        e.begin_add()
        e.accept_rectangle(QRectF(190, 60, 90, 70))
        e.shape_combo.setCurrentText(asset_names()[0])
        e.undo_manual()
        e.render_preview()
        restored, = e.scene
        self.assertEqual(first.key, restored.key)
        self.assertNotEqual(star.source, restored.source)
        self.assertEqual(e.preview.image, render_hollow(e.preview_source, e.settings))

    def test_contextual_controls_preserve_settings(self):
        e=self.editor
        self.assertTrue(e.text_button.isHidden())
        self.assertTrue(e.font_combo.isHidden())
        self.assertTrue(e.symmetry_combo.isHidden())
        self.assertTrue(e.region_controls.isHidden())
        self.assertTrue(e.overlap_hint.isHidden())
        with patch.object(e,'edit_text',return_value=True):e.shape_combo.setCurrentText('文字')
        self.assertFalse(e.text_button.isHidden())
        self.assertFalse(e.font_combo.isHidden())
        self.assertFalse(e.symmetry_combo.isHidden())
        e.symmetry_combo.setCurrentText('文字特殊模式')
        e.placement_combo.setCurrentText('随机散落')
        self.assertTrue(e.symmetry_combo.isHidden())
        self.assertTrue(e.crop_lock.isHidden())
        self.assertTrue(e.restore_button.isHidden())
        e.placement_combo.setCurrentText('对称镂空')
        self.assertEqual(e.settings.symmetry,'文字特殊模式')
        readable=next(name for name in asset_names() if is_readable_shape(name))
        e.shape_combo.setCurrentText(readable)
        self.assertFalse(e.symmetry_combo.isHidden())
        self.assertTrue(e.font_combo.isHidden())
        e.overlap_combo.setCurrentIndex(1)
        self.assertFalse(e.overlap_hint.isHidden())

    def test_distribution_selection_and_random_refresh_are_separate(self):
        e=self.editor
        balanced,concentrated=e.distribution_group.buttons()
        seed=e.settings.seed
        balanced.click()
        self.assertEqual(e.settings.seed,seed)
        e.randomize_button.click()
        self.assertNotEqual(e.settings.seed,seed)
        concentrated.click()
        self.assertEqual(e.settings.distribution,'集中镂空')
        self.assertFalse(e.region_controls.isHidden())
        self.assertFalse(e.clear_region_button.isEnabled())
        e.choose_regions();photo,_=e.visible_rects()
        e.accept_rectangle(QRectF(photo.x()+20,photo.y()+20,80,80))
        self.assertTrue(e.clear_region_button.isEnabled())
        e.clear_region_button.click()
        self.assertIsNone(e.settings.source_region)
        self.assertFalse(e.clear_region_button.isEnabled())
        balanced.click()
        self.assertTrue(e.region_controls.isHidden())

    def test_side_buttons_update_axis_and_export_geometry(self):
        e=self.editor
        e.restore_panel()
        for side in ('上','左','下','右'):
            e.side_buttons[side].click()
            self.assertEqual(e.settings.side,side)
            self.assertEqual(e.side_combo.currentText(),side)
            self.assertEqual(e.ratio_title.text(),'色块高度' if side in ('上','下') else '色块宽度')
            image=e.image_for_export()
            self.assertEqual((image.width(),image.height()),(400,600) if side in ('上','下') else (800,300))

    def test_combined_delete_scope_and_collapsed_tools(self):
        e=self.editor
        e.restore_panel()
        e.render_preview()
        self.assertTrue(e.local_tools.isHidden())
        e.local_toggle.click();APP.processEvents()
        self.assertFalse(e.local_tools.isHidden())
        e.delete_button.click()
        self.assertEqual(e._interaction,'delete')
        e.delete_scope_combo.setCurrentIndex(1)
        self.assertEqual(e._interaction,'hide-fragment')
        item=e.scene[0]
        e.delete_at(item.destination.boundingRect().center())
        self.assertEqual(e.settings.hidden_fragments,(item.key,))
        self.assertEqual(e.settings.excluded,())
        e.undo_button.click()
        self.assertEqual(e.settings.hidden_fragments,())
        e.delete_scope_combo.setCurrentIndex(0);e.delete_button.click()
        e.delete_at(e.scene[0].source.boundingRect().center())
        self.assertTrue(e.settings.excluded)
        e.undo_button.click();self.assertEqual(e.settings.excluded,())
        e.add_button.click();self.assertEqual(e._interaction,'add')
        e.local_toggle.click()
        self.assertIsNone(e._interaction)
        self.assertEqual(e.preview.tool,'pan')


if __name__=='__main__':unittest.main()
