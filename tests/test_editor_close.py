"""各模式关闭、返回主页与整应用退出时的放弃编辑确认。"""

import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent, QThread, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from piccraft.app import HomeWindow, MODES


APP = QApplication.instance() or QApplication([])
YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No


class EditorCloseTests(unittest.TestCase):
    def setUp(self):
        self.home = HomeWindow()
        self.home.source_image = QImage(200, 120, QImage.Format.Format_RGB32)
        self.home.source_image.fill(QColor("#336699"))
        self.home.image_path = Path("sample.png")
        self.home.show()
        self.enterContext(patch("piccraft.collage.segmentation.available", return_value=False))
        self.renderer = self.enterContext(patch("piccraft.halftone.halftone_editor.HalftoneRenderer"))

    def tearDown(self):
        self.home.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def open_mode(self, index):
        self.home.select_mode(index)
        return next(editor for editor in self.home.editors if editor.mode_index == index)

    def test_window_close_cancel_and_confirm_in_every_mode(self):
        source = self.home.source_image.copy()
        for index, (name, _) in enumerate(MODES):
            with self.subTest(mode=name):
                editor = self.open_mode(index)
                discarded = QSignalSpy(editor.editingDiscarded)
                editor.preview.zoom_by(1.25)
                self.assertFalse(editor.close())
                box = editor._back_dialog
                self.assertIsNotNone(box)
                self.assertEqual(box.defaultButton(), box.button(NO))
                editor.close()
                self.assertIs(editor._back_dialog, box)
                box.button(NO).click()
                self.assertIsNone(editor._back_dialog)
                self.assertTrue(editor.isVisible())
                self.assertTrue(editor.back_button.isEnabled())
                self.assertEqual(editor.preview.zoom, 1.25)
                self.assertIn(editor, self.home.editors)
                self.assertEqual(discarded.count(), 0)
                if index == 1:
                    self.renderer.return_value.shutdown.assert_not_called()
                if index == 3:
                    self.assertFalse(editor._closing)
                editor.close()
                editor._back_dialog.button(YES).click()
                self.assertFalse(editor.isVisible())
                self.assertNotIn(editor, self.home.editors)
                self.assertEqual(discarded.count(), 1)
                if index == 1:
                    self.renderer.return_value.shutdown.assert_called_once_with()
                self.assertEqual(self.home.source_image, source)

    def test_escape_and_dismiss_keep_editing_then_return_prompts_once(self):
        editor = self.open_mode(3)
        editor.manual_region_button.click()
        editor.close()
        self.assertIsNotNone(editor._back_dialog)
        QTest.keyClick(editor._back_dialog, Qt.Key.Key_Escape)
        self.assertIsNone(editor._back_dialog)
        self.assertEqual(editor.preview.tool, "rect")
        editor.close()
        editor._back_dialog.close()
        self.assertIsNone(editor._back_dialog)
        self.assertTrue(editor.isVisible())
        self.assertEqual(editor.preview.tool, "rect")
        editor.back_button.click()
        editor._back_dialog.button(YES).click()
        self.assertIsNone(editor._back_dialog)
        self.assertFalse(editor.isVisible())
        self.assertTrue(self.home.isVisible())

    def test_home_close_confirms_all_editors_together(self):
        editors = {self.open_mode(3), self.open_mode(4)}
        self.assertFalse(self.home.close())
        self.home._exit_dialog.button(NO).click()
        self.assertEqual(self.home.editors, editors)
        self.assertTrue(all(editor.isVisible() for editor in editors))
        self.assertFalse(self.home.close())
        self.home._exit_dialog.button(YES).click()
        APP.processEvents()
        self.assertFalse(self.home.editors)
        self.assertFalse(self.home.isVisible())

    def test_home_waits_for_monitor_worker_before_quitting(self):
        editor = self.open_mode(2)
        worker = QThread(editor)
        editor._detection_worker = worker
        worker.start()
        try:
            self.home.close()
            self.home._exit_dialog.button(YES).click()
            APP.processEvents()
            self.assertTrue(self.home.isVisible())
            self.assertIn(editor, self.home.editors)
            self.assertTrue(editor._close_pending)
            self.assertIsNone(editor._back_dialog)
        finally:
            worker.quit()
            worker.wait(3000)
        deadline = time.monotonic() + 3
        while self.home.isVisible() and time.monotonic() < deadline:
            QTest.qWait(20)
        self.assertFalse(self.home.isVisible())
        self.assertFalse(self.home.editors)
