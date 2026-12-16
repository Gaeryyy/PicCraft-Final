import unittest
from unittest.mock import patch

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from piccraft.app import HomeWindow, MODES, ModeCover


APP = QApplication.instance() or QApplication([])


class HomeCoverTests(unittest.TestCase):
    def setUp(self):
        self.home = HomeWindow()
        self.home.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.addCleanup(self.home.deleteLater)
        self.home.resize(self.home.minimumSize())
        self.home.show()
        APP.processEvents()

    def hover(self, button, point):
        # 直接向目标控件发送移动事件，避免桌面光标干扰连续悬停。
        event = QMouseEvent(QEvent.Type.MouseMove, point, button.mapToGlobal(point),
                            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        APP.sendEvent(button, event)
        QTest.qWait(260)

    def test_preview_dashes_visible_on_all_four_edges(self):
        preview = self.home.home_preview
        for scale in (1, 1.25, 1.5, 2):
            with self.subTest(scale=scale):
                image = QImage(preview.size() * scale, QImage.Format.Format_RGB32)
                image.setDevicePixelRatio(scale)
                image.fill(Qt.GlobalColor.white)
                preview.render(image)
                # 跳过圆角，检查每条边的中段都有可见的线段和间隔。
                for horizontal in (True, False):
                    length, depth = image.width(), image.height()
                    if not horizontal:
                        length, depth = depth, length
                    for edge in (range(6), range(depth - 6, depth)):
                        samples = []
                        for i in range(length // 4, length * 3 // 4):
                            samples.append(min(image.pixelColor(i, j).red() if horizontal
                                               else image.pixelColor(j, i).red() for j in edge))
                        self.assertLess(min(samples), 220)
                        self.assertGreater(max(samples), 230)

    def test_home_logo_loads_and_fits(self):
        logo = self.home.logo
        self.assertEqual(logo.accessibleName(), "PICCRAFT")
        self.assertTrue(logo.renderer().isValid())
        self.assertGreater(logo.width(), 0)
        self.assertTrue(self.home.centralWidget().rect().contains(logo.geometry()))
        self.assertLess(logo.geometry().bottom(), self.home.home_preview.mapTo(self.home, QPoint()).y())

    def test_all_examples_fit_and_click_the_matching_mode(self):
        self.assertEqual(len(self.home.mode_buttons), 5)
        with patch.object(self.home, "select_mode") as select:
            for index, button in enumerate(self.home.mode_buttons):
                cover = button.findChild(ModeCover)
                self.assertEqual(button.accessibleName(), MODES[index][0])
                self.assertEqual(len(cover.images), 2 if index == 2 else 1)
                self.assertTrue(all(not image.isNull() for image in cover.images))
                self.assertTrue(self.home.centralWidget().rect().contains(button.geometry()))
                point = cover.mapTo(self.home, cover.rect().center())
                self.assertIs(self.home.childAt(point), button)
                QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=button.mapFrom(self.home, point))
                select.assert_called_with(index)

    def test_no_selection_before_import(self):
        with patch("piccraft.app.QMessageBox.information") as message:
            self.home.mode_buttons[2].click()
            message.assert_called_once()
        self.assertFalse(any(button.isChecked() for button in self.home.mode_buttons))

    def test_hover_shows_each_full_image_inside_home(self):
        preview = self.home.cover_preview
        for button in self.home.mode_buttons:
            cover = button.findChild(ModeCover)
            for row, image in enumerate(cover.images):
                y = cover.height() * (2 * row + 1) // (2 * len(cover.images))
                point = cover.mapTo(button, QPoint(cover.width() // 2, y))
                self.hover(button, point)
                self.assertTrue(preview.isVisible())
                self.assertIs(preview.image, image)
                self.assertFalse(preview.geometry().intersects(button.geometry()))
                self.assertTrue(self.home.centralWidget().rect().contains(preview.geometry()))
                size = preview.pixmap().deviceIndependentSize()
                self.assertGreater(size.width(), cover.width())
                self.assertAlmostEqual(size.width() / size.height(), image.width() / image.height(), delta=.02)
        APP.sendEvent(button, QEvent(QEvent.Type.Leave))
        self.assertFalse(preview.isVisible())

    def test_click_dismisses_hover_and_opens_mode(self):
        button = self.home.mode_buttons[3]
        point = button.findChild(ModeCover).geometry().center()
        self.hover(button, point)
        self.assertTrue(self.home.cover_preview.isVisible())
        with patch.object(self.home, "select_mode") as select:
            QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=point)
            select.assert_called_once_with(3)
        self.assertFalse(self.home.cover_preview.isVisible())
