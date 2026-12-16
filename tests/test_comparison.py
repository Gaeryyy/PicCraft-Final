"""原图暂显、分屏拖动和不同编辑模式的交互回归。"""

import unittest
from dataclasses import replace
from unittest.mock import patch

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from piccraft.collage.outline_editor import OutlineEditor
from piccraft.common.editor import EditorWindow
from piccraft.glitch.glitch_editor import GlitchEditor
from piccraft.hollow.hollow_editor import HollowEditor
from piccraft.surveillance.surveillance import MonitorBox
from piccraft.surveillance.surveillance_editor import SurveillanceEditor


APP = QApplication.instance() or QApplication([])
SPACE = Qt.Key.Key_Space
LEFT = Qt.MouseButton.LeftButton
SOURCE = QColor("#2369a2")
EFFECT = QColor("#ea6b35")


def photo(color):
    image = QImage(480, 320, QImage.Format.Format_ARGB32)
    image.fill(color)
    return image


def pixel(preview, point):
    # QWidget 坐标使用逻辑像素，窗口截图使用设备像素。
    shot = preview.grab().toImage()
    return shot.pixelColor((point * shot.devicePixelRatio()).toPoint())


def drag(preview, start, end):
    QTest.mousePress(preview, LEFT, pos=start.toPoint())
    QTest.mouseMove(preview, end.toPoint())
    QTest.mouseRelease(preview, LEFT, pos=end.toPoint())


class ComparisonTests(unittest.TestCase):
    def open_editor(self, cls=EditorWindow, index=0):
        editor = cls(photo(SOURCE), "sample.png", index, "测试")
        self.addCleanup(editor.discard_and_close)
        if cls is EditorWindow:
            editor.result_image = editor.preview.image = photo(EFFECT)
        editor.show()
        APP.processEvents()
        return editor

    def test_space_keeps_transform_and_shows_latest_effect_on_release(self):
        editor = self.open_editor()
        view = editor.preview
        view.zoom_by(1.6)
        view.pan = QPointF(35, -29)
        before = view.image_rect()
        point = view.viewport_rect().center()
        self.assertEqual(pixel(view, point), EFFECT)
        QTest.keyPress(editor.export_button, SPACE)
        self.assertFalse(editor.export_button.isDown())
        self.assertEqual(pixel(view, point), SOURCE)
        self.assertEqual(editor.image_for_export(), photo(EFFECT))
        APP.sendEvent(view, QKeyEvent(QEvent.Type.KeyRelease, SPACE, Qt.KeyboardModifier.NoModifier, " ", True))
        self.assertEqual(pixel(view, point), SOURCE)
        # 模拟按住空格时后台送达的预览。
        view.image = photo(QColor("green"))
        self.assertEqual(pixel(view, point), SOURCE)
        QTest.keyRelease(view, SPACE)
        self.assertEqual(pixel(view, point), QColor("green"))
        self.assertEqual(view.image_rect(), before)

    def test_button_hold_and_window_deactivation(self):
        editor = self.open_editor()
        compare = editor.comparison
        QTest.mousePress(compare.hold_button, LEFT)
        self.assertTrue(compare.active)
        QTest.mouseRelease(compare.hold_button, LEFT)
        self.assertFalse(compare.active)
        QTest.keyPress(editor.preview, SPACE)
        self.assertTrue(compare.active)
        APP.sendEvent(editor, QEvent(QEvent.Type.WindowDeactivate))
        self.assertFalse(compare.active)
        self.assertFalse(compare.hold_button.isDown())

    def test_split_drag_space_double_click_escape_and_export(self):
        editor = self.open_editor()
        view = editor.preview
        view.zoom_by(1.25)
        view.pan = QPointF(-27, 15)
        before = view.image_rect()
        compare = editor.comparison
        compare.split_button.click()
        area = compare.visible_photo()
        offset = QPointF(area.width() * .25, 0)
        center = area.center()
        self.assertEqual(pixel(view, center - offset), SOURCE)
        self.assertEqual(pixel(view, center + offset), EFFECT)
        drag(view, center, center + offset)
        self.assertAlmostEqual(compare.split_position, .75, delta=.01)
        self.assertEqual(pixel(view, center), SOURCE)
        self.assertEqual(editor.image_for_export(), photo(EFFECT))
        QTest.keyPress(view, SPACE)
        self.assertEqual(pixel(view, center + offset), SOURCE)
        QTest.keyRelease(view, SPACE)
        self.assertAlmostEqual(compare.split_position, .75, delta=.01)
        self.assertEqual(pixel(view, center + offset * 1.5), EFFECT)
        QTest.mouseDClick(view, LEFT, pos=(center + offset).toPoint())
        self.assertEqual(compare.split_position, .5)
        QTest.keyClick(view, Qt.Key.Key_Escape)
        self.assertFalse(compare.active)
        self.assertEqual(view.image_rect(), before)
        self.assertEqual(pixel(view, center), EFFECT)

    def test_hollow_photo_stays_aligned_on_every_side(self):
        editor = self.open_editor(HollowEditor)
        view = editor.preview
        editor.comparison.split_button.click()
        for side in ("左", "右", "上", "下"):
            with self.subTest(side=side):
                editor.settings = replace(editor.settings, side=side, ratio=60, color=EFFECT.name())
                editor.render_preview()
                photo_rect, panel = editor.visible_rects()
                displayed = view.to_widget_rect(photo_rect)
                self.assertEqual(editor.comparison.visible_photo(), displayed.intersected(view.viewport_rect()))
                self.assertEqual(pixel(view, displayed.center() - QPointF(displayed.width() / 4, 0)), SOURCE)
                QTest.keyPress(view, SPACE)
                self.assertEqual(pixel(view, displayed.center()), SOURCE)
                self.assertEqual(pixel(view, view.to_widget_rect(panel).center()), QColor("#eef0f3"))
                QTest.keyRelease(view, SPACE)
                self.assertEqual(view.to_widget_rect(photo_rect), displayed)

    def test_comparison_does_not_draw_a_glitch_selection_or_steal_spaces(self):
        editor = self.open_editor(GlitchEditor, 4)
        editor.comparison.split_button.click()
        view = editor.preview
        center = editor.comparison.visible_photo().center()
        drag(view, center, center + QPointF(65, 35))
        self.assertFalse(view.selections)
        self.assertFalse(view.manual_mode)
        editor.style_combo.setCurrentIndex(1)
        panel = editor.terminal_panel
        panel.pool_combo.setCurrentIndex(panel.pool_combo.findData("custom"))
        panel.custom_edit.setPlainText("")
        QTest.keyClicks(panel.custom_edit, "A B")
        self.assertEqual(panel.custom_edit.toPlainText(), "A B")

    def test_monitor_drag_does_not_move_box_or_export_comparison(self):
        editor = self.open_editor(SurveillanceEditor, 2)
        view = editor.preview
        box = MonitorBox(.3, .3, .4, .4)
        view.boxes.append(box)
        view.selected_id = box.id
        before = editor.image_for_export()
        editor.comparison.split_button.click()
        center = editor.comparison.visible_photo().center()
        drag(view, center, center + QPointF(80, 10))
        QTest.keyClick(view, Qt.Key.Key_Delete)
        self.assertEqual(view.boxes, [box])
        self.assertEqual((box.x, box.y), (.3, .3))
        self.assertEqual(pixel(view, center), SOURCE)
        self.assertEqual(editor.image_for_export(), before)

    def test_collage_region_tool_survives_comparison(self):
        with patch("piccraft.collage.segmentation.available", return_value=False):
            editor = self.open_editor(OutlineEditor, 3)
        editor.begin_region()
        editor.comparison.split_button.click()
        center = editor.comparison.visible_photo().center()
        drag(editor.preview, center, center - QPointF(65, 35))
        self.assertIsNone(editor.settings.region)
        editor.comparison.split_button.click()
        self.assertEqual(editor.preview.tool, "rect")
        self.assertEqual(editor.preview.allowed_rect, QRectF(0, 0, 480, 320))
