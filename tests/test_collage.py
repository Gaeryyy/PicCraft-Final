"""背景拼贴的选区恢复、预览与原尺寸导出回归。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from piccraft.collage.outline_editor import OutlineEditor


APP = QApplication.instance() or QApplication([])


class CollageTests(unittest.TestCase):
    def setUp(self):
        # 长边超过预览上限，确保误用缩略图能被发现。
        self.image = QImage(1200, 240, QImage.Format.Format_RGB32)
        self.image.fill(QColor("#224466"))
        with patch("piccraft.collage.segmentation.available", return_value=False):
            self.editor = OutlineEditor(self.image, "sample.png", 3, "背景拼贴")
        self.addCleanup(self.editor.deleteLater)
        mask = np.zeros((240, 1200), dtype=bool)
        mask[60:180, 240:960] = True
        self.editor._on_mask_ready(mask)

    def refresh(self):
        self.editor.timer.stop()
        self.editor.render_preview()

    def select_half(self, left):
        self.editor.manual_region_button.click()
        self.editor.accept_rectangle(QRectF(0 if left else 500, 0, 500, 200))
        self.refresh()

    def test_restore_automatic_after_cropped_preview(self):
        original = self.editor.result_image.copy()
        self.select_half(left=True)
        self.assertNotEqual(self.editor.result_image, original)
        self.editor.auto_region_button.click()
        self.refresh()
        self.assertEqual(self.editor.result_image, original)
        self.assertAlmostEqual(self.editor.structure()["coverage"], 0.30)

    def test_reselect_and_restore_after_cropped_export(self):
        original = self.editor.image_for_export()
        self.select_half(left=True)
        left = self.editor.image_for_export()
        self.assertNotEqual(left, original)
        self.select_half(left=False)
        self.assertFalse(self.editor.structure()["fallback"])
        right = self.editor.image_for_export()
        self.assertEqual(right.pixelColor(840, 120), self.image.pixelColor(840, 120))
        self.assertEqual(right.pixelColor(720, 20), QColor("white"))
        self.editor.auto_region_button.click()
        self.refresh()
        self.assertEqual(self.editor.image_for_export(), original)

    def test_failed_full_render_never_writes_preview_and_can_retry(self):
        preview = self.editor.result_image.copy()
        self.assertNotEqual(preview.size(), self.image.size())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "result.png"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                for error in (MemoryError(), ValueError("无法生成主体轮廓")):
                    with self.subTest(error=type(error).__name__):
                        with patch("piccraft.collage.outline_editor.build_structure", side_effect=error), \
                                patch.object(QMessageBox, "warning") as warning:
                            self.editor.export_image()
                        self.assertFalse(path.exists())
                        warning.assert_called_once()
                        self.assertTrue(warning.call_args.args[2].strip())
                        self.assertEqual(self.editor.result_image, preview)
                        self.assertNotIn("已导出", self.editor.statusBar().currentMessage())
                self.editor.export_image()
            self.assertEqual(QImage(str(path)).size(), self.image.size())

    def test_wrong_size_render_does_not_overwrite_existing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "existing.jpg"
            path.write_bytes(b"original")
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")), \
                    patch("piccraft.collage.outline_editor.render_outline", return_value=self.editor.result_image), \
                    patch.object(QMessageBox, "warning") as warning:
                self.editor.export_image()
            self.assertEqual(path.read_bytes(), b"original")
            warning.assert_called_once()
