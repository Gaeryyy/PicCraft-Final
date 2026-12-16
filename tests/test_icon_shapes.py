"""用户图案的轮廓、原文件完整性与编辑流程检查。"""

from piccraft.paths import PROJECT_ROOT

from dataclasses import replace
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QFileDialog

from piccraft.hollow.hollow import HollowSettings, render_hollow, shape_path
from piccraft.hollow.hollow_editor import HollowEditor
from piccraft.hollow.icon_shapes import asset_catalog, asset_names, asset_path, is_readable_shape, shape_icon


APP = QApplication.instance() or QApplication([])
ROOT = PROJECT_ROOT


class ImportedIconTests(unittest.TestCase):
    def test_all_sources_preserved_and_assets_present(self):
        catalog = asset_catalog()
        self.assertEqual(len(catalog), 37)
        self.assertEqual(len(set(asset_names())), len(catalog))
        for item in catalog:
            with self.subTest(icon=item["id"]):
                original = ROOT / "original icon design" / item["source"]
                self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), item["source_sha256"])
                self.assertTrue((ROOT / "assets/hollow_shapes/imported" / f'{item["id"]}.svg').exists())

    def test_vector_bounds_thumbnails_and_internal_holes(self):
        for name in asset_names():
            path = shape_path(name)
            self.assertFalse(path.isEmpty())
            self.assertAlmostEqual(path.boundingRect().height(), 1, places=4)
            self.assertFalse(shape_icon(path).pixmap(36,36).isNull())
        drop = next(name for name in asset_names() if "空心水滴" in name)
        path = asset_path(drop)
        self.assertFalse(path.contains(path.boundingRect().center()))

    def test_every_asset_renders_in_both_layouts(self):
        image = QImage(240,320,QImage.Format.Format_RGB32)
        image.fill(QColor("#a7cad8"))
        for name in asset_names():
            for mode in ("对称镂空", "随机散落"):
                with self.subTest(icon=name, mode=mode):
                    settings = HollowSettings(shape=name, placement=mode, count=3)
                    result = render_hollow(image, settings)
                    self.assertEqual((result.width(),result.height()), (480,320))
                    self.assertNotEqual(result.pixelColor(0,0), result.pixelColor(479,319))

    def test_lettering_assets_remain_readable_in_special_mode(self):
        image = QImage(400,400,QImage.Format.Format_RGB32)
        image.fill(QColor("white"))
        kiss = next(name for name in asset_names() if "Kiss" in name)
        self.assertTrue(is_readable_shape(kiss))
        settings = HollowSettings(shape=kiss, count=1)
        strict = render_hollow(image,settings)
        readable = render_hollow(image,replace(settings,symmetry="文字特殊模式"))
        self.assertEqual(strict.copy(0,0,400,400), readable.copy(0,0,400,400))
        self.assertNotEqual(strict,readable)

    def test_dropdown_preview_and_export(self):
        image = QImage(600,800,QImage.Format.Format_RGB32)
        image.fill(QColor("#aacbba"))
        editor = HollowEditor(image,"sample.png",0,"镂空拼接")
        try:
            for name in asset_names():
                index = editor.shape_combo.findText(name)
                self.assertGreaterEqual(index,0)
                editor.shape_combo.setCurrentIndex(index)
                self.assertEqual(editor.settings.shape,name)
                self.assertFalse(editor.font_combo.isEnabled())
            editor.render_preview()
            with TemporaryDirectory() as temporary:
                destination = str(Path(temporary)/"result.png")
                with patch.object(QFileDialog,"getSaveFileName",return_value=(destination,"")):
                    editor.export_image()
                exported = QImage(destination)
                self.assertEqual(exported.size(),editor.image_for_export().size())
                self.assertFalse(exported.isNull())
        finally:
            editor.timer.stop()
            editor.discard_and_close()


if __name__ == "__main__":
    unittest.main()
