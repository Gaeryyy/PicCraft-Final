"""运行：python -m unittest test_hollow。"""

from dataclasses import replace
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from piccraft.hollow.hollow import HollowSettings, canvas_geometry, cutout_paths, render_hollow
from piccraft.common.palette import harmonious_colors, choose_recommended_color
from piccraft.hollow.hollow_editor import HollowEditor
from PySide6.QtWidgets import QMessageBox


APP = QApplication.instance() or QApplication([])


class HollowTests(unittest.TestCase):
    def setUp(self):
        self.source = QImage(320, 400, QImage.Format.Format_RGB32)
        self.source.fill(QColor("#f4ab63"))
        painter = QPainter(self.source)
        painter.fillRect(0, 0, 160, 200, QColor("#36b7bd"))
        painter.end()
        self.settings = HollowSettings(seed=42, shape="圆点")

    def test_all_shapes_sides_and_modes(self):
        for shape in ("爱心", "圆点", "水滴", "音符", "星星", "文字"):
            for side in ("上", "下", "左", "右"):
                for placement in ("对称镂空", "随机散落"):
                    with self.subTest(shape=shape, side=side, placement=placement):
                        settings = replace(self.settings, shape=shape, side=side,
                                           placement=placement, ratio=60, text="你好")
                        output = render_hollow(self.source, settings)
                        size, _, _ = canvas_geometry(320, 400, settings)
                        self.assertEqual((output.width(), output.height()), size)
                        self.assertFalse(output.isNull())

    def test_symmetric_cutouts_match_original_fragments(self):
        for side in ("上", "下", "左", "右"):
            settings = replace(self.settings, side=side)
            output = render_hollow(self.source, settings)
            _, origin, panel = canvas_geometry(320, 400, settings)
            for path in cutout_paths(320, 400, settings):
                center = path.boundingRect().center()
                x, y = int(center.x()), int(center.y())
                self.assertEqual(output.pixelColor(x + int(origin.x()), y + int(origin.y())), QColor("black"))
                tx = 319 - x if side in ("左", "右") else x
                ty = 399 - y if side in ("上", "下") else y
                self.assertEqual(output.pixelColor(tx + int(panel.x()), ty + int(panel.y())), self.source.pixelColor(x, y))

    def test_deterministic_and_non_destructive(self):
        before = self.source.copy()
        first = render_hollow(self.source, self.settings)
        self.assertEqual(first, render_hollow(self.source, self.settings))
        self.assertEqual(self.source, before)
        self.assertNotEqual(first, render_hollow(self.source, replace(self.settings, seed=43)))

    def test_distribution_refresh_and_size(self):
        base = list(cutout_paths(320, 400, self.settings))
        larger = list(cutout_paths(320, 400, replace(self.settings, scale=150)))
        self.assertGreater(larger[0].boundingRect().width(), base[0].boundingRect().width())
        self.assertEqual(len(base), len(larger))
        for first, second in zip(base, larger):
            # 靠边图案放大时可以向内移，保证不被原图边界截断。
            from PySide6.QtCore import QRectF
            self.assertTrue(QRectF(-.001,-.001,320.002,400.002).contains(second.boundingRect()))
        balanced = render_hollow(self.source, self.settings)
        self.assertNotEqual(balanced, render_hollow(self.source, replace(self.settings, distribution="集中镂空")))

    def test_export_geometry(self):
        for side in ("左", "右"):
            output = render_hollow(self.source, replace(self.settings, side=side, placement="随机散落", ratio=50))
            self.assertEqual(output.size().width(), 480)
            self.assertEqual(output.size().height(), 400)
        for side in ("上", "下"):
            output = render_hollow(self.source, replace(self.settings, side=side, placement="随机散落", ratio=50))
            self.assertEqual(output.size().width(), 320)
            self.assertEqual(output.size().height(), 600)

    def test_symmetry_crops_outer_edge_without_relayout(self):
        for side in ("左", "右", "上", "下"):
            full_settings = replace(self.settings, side=side)
            full = render_hollow(self.source, full_settings)
            cropped_settings = replace(full_settings, ratio=55)
            cropped = render_hollow(self.source, cropped_settings)
            size, _, _ = canvas_geometry(320, 400, cropped_settings)
            x = full.width() - size[0] if side == "左" else 0
            y = full.height() - size[1] if side == "上" else 0
            self.assertEqual(cropped, full.copy(x, y, *size))

    def test_count_is_exact_in_both_distributions(self):
        for count in (1, 20, 60):
            for distribution in ("均衡镂空", "集中镂空"):
                settings = replace(self.settings, count=count, distribution=distribution)
                self.assertEqual(len(list(cutout_paths(320, 400, settings))), count)

    def test_readable_text_changes_only_destination(self):
        white = QImage(1000, 1000, QImage.Format.Format_RGB32)
        white.fill(Qt.GlobalColor.white)
        for side in ("左", "右", "上", "下"):
            strict = replace(self.settings, shape="文字", text="F", font_family="Arial", count=1, side=side)
            special = replace(strict, symmetry="文字特殊模式")
            original = render_hollow(white, strict)
            readable = render_hollow(white, special)
            _, photo, panel = canvas_geometry(1000, 1000, strict)
            self.assertEqual(original.copy(int(photo.x()), int(photo.y()), 1000, 1000),
                             readable.copy(int(photo.x()), int(photo.y()), 1000, 1000))
            self.assertNotEqual(original, readable)
            path = list(cutout_paths(1000, 1000, special))[0]
            bounds = path.boundingRect()
            tx = 1000 - bounds.right() if side in ("左", "右") else bounds.x()
            ty = 1000 - bounds.bottom() if side in ("上", "下") else bounds.y()
            # 采样 F 的正向竖笔画；如果字形镜像，笔画会移动到另一侧或上下翻转。
            from PySide6.QtCore import QPointF
            from PySide6.QtGui import QTransform
            moved = QTransform.fromTranslate(panel.x()+tx-bounds.x(), panel.y()+ty-bounds.y()).map(path)
            checked = 0
            rect = moved.boundingRect().toAlignedRect()
            for y in range(rect.top()+2, rect.bottom()-2, 3):
                for x in range(rect.left()+2, rect.right()-2, 3):
                    if all(moved.contains(QPointF(x+dx+.5, y+dy+.5)) for dx, dy in ((0,0),(-2,0),(2,0),(0,-2),(0,2))):
                        self.assertEqual(readable.pixelColor(x, y), QColor("white"))
                        checked += 1
            self.assertGreater(checked, 0)

    def test_palette_is_offline_and_image_related(self):
        from random import Random
        red = QImage(40, 40, QImage.Format.Format_RGB32)
        red.fill(QColor("#cc4444"))
        blue = QImage(red.size(), red.format())
        blue.fill(QColor("#3344cc"))
        colors = harmonious_colors(red)
        self.assertNotEqual(colors, harmonious_colors(blue))
        for value in colors:
            color = QColor(value)
            self.assertTrue(color.isValid())
            self.assertNotEqual(value, "#000000")
            self.assertTrue(color.hueF() < .1 or color.hueF() > .9)
        picked = choose_recommended_color(colors, rng=Random(42))
        self.assertNotEqual(picked, choose_recommended_color(colors, picked, Random(42)))

    def test_crop_confirmation_and_controls(self):
        editor = HollowEditor(self.source, "sample.png", 0, "镂空拼接")
        try:
            editor.restore_panel()
            self.assertNotEqual(editor.settings.color, "#000000")
            self.assertTrue(editor.ratio_slider.isEnabled())
            seed = editor.settings.seed
            before = editor.image_for_export()
            editor.ratio_slider.setValue(70)
            APP.processEvents()
            dialog = editor._ratio_dialog
            self.assertIsNotNone(dialog)
            editor.change_ratio(60)
            self.assertIs(editor._ratio_dialog,dialog)
            dialog.close()
            APP.processEvents()
            self.assertIsNone(editor._ratio_dialog)
            self.assertEqual(editor.ratio_slider.value(), 100)
            self.assertEqual(editor.settings.ratio, 100)
            self.assertEqual(before, editor.image_for_export())
            editor.ratio_slider.setValue(70)
            APP.processEvents()
            editor._ratio_dialog.done(QMessageBox.StandardButton.Yes)
            APP.processEvents()
            self.assertEqual(editor.settings.ratio, 70)
            self.assertEqual(editor.image_for_export().width(), 544)
            with patch.object(QMessageBox, "information") as information:
                editor.ratio_slider.setValue(80)
                information.assert_not_called()
            self.assertEqual(editor.settings.ratio, 70)
            editor.restore_panel()
            self.assertEqual(editor.settings.ratio, 100)
            editor.placement_combo.setCurrentIndex(1)
            with patch.object(QMessageBox, "question") as question:
                editor.ratio_slider.setValue(150)
                question.assert_not_called()
            self.assertEqual(editor.settings.ratio, 150)
            editor.placement_combo.setCurrentIndex(0)
            self.assertEqual(editor.settings.ratio, 100)
            self.assertEqual(editor.ratio_slider.maximum(), 100)
            editor.count_slider.setValue(45)
            self.assertEqual(editor.settings.count, 45)
            editor.symmetry_combo.setCurrentIndex(1)
            self.assertEqual(editor.settings.symmetry, "文字特殊模式")
            previous = editor.settings.color
            editor.refresh_color()
            self.assertNotEqual(editor.settings.color, previous)
            self.assertEqual(editor.settings.seed, seed)
            self.assertGreater(editor.font_combo.count(), 1)
        finally:
            editor.timer.stop()
            editor.discard_and_close()


if __name__ == "__main__":
    unittest.main()
