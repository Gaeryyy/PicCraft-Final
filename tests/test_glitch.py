"""数码故障：蒙版范围、天空识别、随机稳定性与编辑状态测试。"""

from pathlib import Path
import unittest

import numpy as np
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent
from PySide6.QtWidgets import QApplication

from piccraft.glitch.glitch import defaults, mask_for, qimage_to_array, render_glitch, sky_coverage
from piccraft.glitch.glitch_editor import GlitchEditor, GlitchPreview

APP = QApplication.instance() or QApplication([])


def textured(width=640, height=480):
    array = np.zeros((height, width, 4), np.uint8)
    array[:, :, 3] = 255
    yy, xx = np.mgrid[0:height, 0:width]
    array[:, :, 0] = (xx*255//width)
    array[:, :, 1] = (yy*255//height)
    array[:, :, 2] = ((xx+yy)*255//(width+height))
    return QImage(array.data, width, height, width*4,
                  QImage.Format.Format_RGBA8888).copy()


def sky_photo(width=400, height=300):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#2f6fbb"))
    for y in range(int(height*.7), height):
        for x in range(width):
            image.setPixelColor(x, y, QColor("#4b7f3a"))
    return image


def green_photo(width=400, height=300):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#3e7a35"))
    return image


def signature(image):
    return bytes(image.convertToFormat(QImage.Format.Format_RGBA8888).constBits())


def manual_settings(**overrides):
    settings = defaults()
    settings.update(mode="manual", rects=[(.25, .25, .5, .5)], seed=4242, strength=.8)
    settings.update(overrides)
    return settings


class MaskTests(unittest.TestCase):
    def test_manual_mask_stays_inside_selection(self):
        image = textured()
        mask = mask_for(image, manual_settings())
        self.assertTrue(mask.any())
        self.assertFalse(mask[:120, :].any())
        self.assertFalse(mask[:, :160].any())
        self.assertFalse(mask[:, 481:].any())

    def test_sky_detection_and_fallback(self):
        self.assertGreater(sky_coverage(sky_photo()), .15)
        self.assertLess(sky_coverage(green_photo()), .01)

    def test_auto_sky_on_green_photo_keeps_original(self):
        image = green_photo()
        rendered = render_glitch(image, defaults())
        self.assertEqual(signature(rendered), signature(image))


class RenderTests(unittest.TestCase):
    def test_manual_effect_keeps_pixels_outside_selection(self):
        image = textured()
        rendered = render_glitch(image, manual_settings())
        for x, y in ((5, 5), (600, 30), (20, 440), (630, 470)):
            self.assertEqual(rendered.pixelColor(x, y), image.pixelColor(x, y))
        left, top = int(640*.25), int(480*.25)
        right, bottom = int(640*.75), int(480*.75)
        original = qimage_to_array(image)
        changed = qimage_to_array(rendered)
        region = changed[top:bottom, left:right, :3] != original[top:bottom, left:right, :3]
        self.assertTrue(region.any())

    def test_vertical_direction_keeps_outside_pixels(self):
        image = textured()
        rendered = render_glitch(image, manual_settings(direction="v"))
        self.assertEqual(rendered.pixelColor(5, 5), image.pixelColor(5, 5))
        self.assertEqual(rendered.pixelColor(630, 470), image.pixelColor(630, 470))

    def test_same_seed_is_stable_and_reroll_changes(self):
        image = textured()
        first = signature(render_glitch(image, manual_settings(seed=77)))
        second = signature(render_glitch(image, manual_settings(seed=77)))
        third = signature(render_glitch(image, manual_settings(seed=99)))
        self.assertEqual(first, second)
        self.assertNotEqual(first, third)

    def test_face_protection_keeps_face_pixels(self):
        image = textured()
        settings = manual_settings(rects=[(0, 0, 1, 1)], strength=.9)
        settings.update(protect_face=True, face_rects=[(.3, .25, .4, .4)])
        rendered = render_glitch(image, settings)
        original = qimage_to_array(image)
        changed = qimage_to_array(rendered)
        face = (slice(int(480*.44), int(480*.46)), slice(int(640*.49), int(640*.51)))
        self.assertFalse((changed[face][:, :, :3] != original[face][:, :, :3]).any())
        corner = (slice(8, 28), slice(8, 28))
        self.assertTrue((changed[corner][:, :, :3] != original[corner][:, :, :3]).any())

    def test_no_selection_returns_original(self):
        image = textured()
        rendered = render_glitch(image, manual_settings(rects=[]))
        self.assertEqual(signature(rendered), signature(image))

    def test_multiple_selections_glitch_each_region_only(self):
        image = textured()
        rects = [(.05, .05, .2, .2), (.7, .7, .2, .2)]
        rendered = render_glitch(image, manual_settings(rects=rects))
        original = qimage_to_array(image)
        changed = qimage_to_array(rendered)

        def changed_inside(rect):
            x, y, width, height = rect
            left, right = int(640*x), int(640*(x+width))
            top, bottom = int(480*y), int(480*(y+height))
            return (changed[top:bottom, left:right, :3] !=
                    original[top:bottom, left:right, :3]).any()

        self.assertTrue(changed_inside(rects[0]))
        self.assertTrue(changed_inside(rects[1]))
        gap = changed[int(480*.35):int(480*.6), int(640*.3):int(640*.65), :3] != \
            original[int(480*.35):int(480*.6), int(640*.3):int(640*.65), :3]
        self.assertFalse(gap.any())


class PreviewTests(unittest.TestCase):
    def test_drag_normalizes_and_escape_removes_last(self):
        preview = GlitchPreview(textured())
        preview.manual_mode = True
        preview._drag_origin = preview.to_image(preview.viewport_rect().topLeft())
        preview._drag_current = preview.to_image(preview.viewport_rect().bottomRight())
        rect = preview._normalized_drag()
        self.assertIsNotNone(rect)
        self.assertAlmostEqual(sum(rect[i] for i in (0, 2)), 1.0, places=3)
        preview._drag_origin = preview._drag_current = None
        preview.selections = [rect, (.1, .1, .2, .2)]
        changed = []
        preview.selectionChanged.connect(lambda: changed.append(True))
        preview.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                                       Qt.KeyboardModifier.NoModifier))
        self.assertEqual(preview.selections, [rect])
        self.assertEqual(len(changed), 1)
        preview.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                                       Qt.KeyboardModifier.NoModifier))
        self.assertEqual(preview.selections, [])
        self.assertEqual(len(changed), 2)


class EditorTests(unittest.TestCase):
    def test_editor_exports_full_resolution_and_reports_missing_sky(self):
        editor = GlitchEditor(green_photo(640, 480), Path("sample.png"), 4, "数码故障")
        try:
            self.assertIn("未识别到天空", editor.note.text())
            exported = editor.image_for_export()
            self.assertEqual((exported.width(), exported.height()), (640, 480))
        finally:
            editor.discard_and_close()
            editor.deleteLater()

    def test_face_protection_toggle_updates_state(self):
        editor = GlitchEditor(textured(), Path("sample.png"), 4, "数码故障")
        try:
            editor.face_check.setChecked(True)
            self.assertTrue(editor.settings["protect_face"])
            self.assertIn("人脸", editor.note.text())
            editor.face_check.setChecked(False)
            self.assertFalse(editor.settings["protect_face"])
        finally:
            editor.discard_and_close()
            editor.deleteLater()

    def test_preset_switch_updates_parameters(self):
        editor = GlitchEditor(sky_photo(320, 240), Path("sample.png"), 4, "数码故障")
        try:
            self.assertEqual(editor.settings["preset"], "tear")
            editor.preset_combo.setCurrentIndex(1)
            self.assertEqual(editor.settings["preset"], "smear")
            self.assertEqual(editor.settings["streak"], 85)
            self.assertFalse(editor.block_slider.isEnabled())
        finally:
            editor.discard_and_close()
            editor.deleteLater()


if __name__ == "__main__":
    unittest.main()
