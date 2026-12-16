"""终端美学：渲染稳定性、滤镜/故障与编辑窗口风格切换测试。"""

from pathlib import Path
import unittest

from PySide6.QtWidgets import QApplication

from piccraft.glitch.terminal import CODE_POOLS, FILTER_PRESETS, LAYOUTS, defaults, render_terminal
from piccraft.glitch.terminal_controls import TerminalControls
from piccraft.glitch.glitch_editor import GlitchEditor
from tests.test_glitch import signature, textured

APP = QApplication.instance() or QApplication([])


def busy_settings(**overrides):
    settings = defaults()
    settings.update(seed=2024, density=20, size=12, filter=1, filter_mix=45,
                    rgb=40, scan=30, char=20, heavy=30, glow=20, blur=30,
                    custom="const you = here;")
    settings.update(overrides)
    return settings


class RenderTests(unittest.TestCase):
    def test_all_layouts_render_at_input_size(self):
        image = textured(360, 240)
        for layout in LAYOUTS:
            rendered = render_terminal(image, busy_settings(layout=layout))
            self.assertEqual((rendered.width(), rendered.height()), (360, 240), layout)

    def test_same_seed_is_stable_and_new_seed_changes(self):
        image = textured(360, 240)
        first = render_terminal(image, busy_settings())
        second = render_terminal(image, busy_settings())
        other = render_terminal(image, busy_settings(seed=99))
        self.assertEqual(signature(first), signature(second))
        self.assertNotEqual(signature(first), signature(other))

    def test_filter_rgb_and_scanlines_change_pixels(self):
        image = textured(360, 240)
        base = render_terminal(image, busy_settings(
            filter=0, filter_mix=0, rgb=0, scan=0, heavy=0))
        self.assertNotEqual(signature(render_terminal(
            image, busy_settings(filter=2, filter_mix=60, rgb=0, scan=0, heavy=0))),
            signature(base))
        self.assertNotEqual(signature(render_terminal(
            image, busy_settings(filter=0, filter_mix=0, rgb=50, scan=0, heavy=0))),
            signature(base))
        self.assertNotEqual(signature(render_terminal(
            image, busy_settings(filter=0, filter_mix=0, rgb=0, scan=60, heavy=0))),
            signature(base))

    def test_custom_code_and_extreme_parameters(self):
        image = textured(300, 200)
        for pool in CODE_POOLS:
            rendered = render_terminal(image, busy_settings(
                pool=pool, custom="你好，世界", density=80, size=40,
                curve=100, char=100, glow=100, blur=100))
            self.assertEqual((rendered.width(), rendered.height()), (300, 200), pool)
        empty = render_terminal(image, busy_settings(pool="custom", custom=""))
        self.assertEqual((empty.width(), empty.height()), (300, 200))


class ControlsTests(unittest.TestCase):
    def test_filter_and_color_presets_apply(self):
        settings = defaults()
        panel = TerminalControls(settings)
        try:
            panel.filter_combo.setCurrentIndex(2)
            self.assertEqual(panel.filter_combo.currentData(), 2)
            self.assertEqual(settings["dark"], FILTER_PRESETS[2][1])
            self.assertEqual(settings["light"], FILTER_PRESETS[2][2])
            self.assertEqual(settings["filter_mix"], 20)
            panel.color_combo.setCurrentIndex(3)
            self.assertEqual(settings["c1"], "#f4a261")
        finally:
            panel.deleteLater()


class EditorTests(unittest.TestCase):
    def test_switch_to_terminal_and_export_full_resolution(self):
        editor = GlitchEditor(textured(480, 320), Path("sample.png"), 4, "数码故障")
        try:
            editor.style_combo.setCurrentIndex(1)
            self.assertEqual(editor.style, "terminal")
            self.assertTrue(editor.datamosh_panel.isHidden())
            self.assertFalse(editor.terminal_panel.isHidden())
            self.assertIn("终端美学", editor.note.text())
            editor.terminal_settings.update(seed=7, density=10)
            editor.refresh()
            exported = editor.image_for_export()
            self.assertEqual((exported.width(), exported.height()), (480, 320))
            editor.style_combo.setCurrentIndex(0)
            self.assertEqual(editor.style, "glitch")
            self.assertEqual((editor.image_for_export().width(),
                              editor.image_for_export().height()), (480, 320))
        finally:
            editor.discard_and_close()
            editor.deleteLater()


if __name__ == "__main__":
    unittest.main()
