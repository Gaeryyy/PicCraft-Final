"""数码监控的框数据、渲染与编辑交互回归检查。"""

import unittest

from PySide6.QtCore import QCoreApplication, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from piccraft.surveillance.surveillance import MonitorBox, magnifier_placements, render_surveillance
from piccraft.surveillance.surveillance_editor import SurveillanceEditor
from piccraft.surveillance.surveillance_invert import extract_subject_mask, extract_subject_masks


APP = QApplication.instance() or QApplication([])


def photo(width=400, height=300):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#808080"))
    return image


def signature(image):
    converted = image.convertToFormat(QImage.Format.Format_RGB32)
    return bytes(converted.constBits())


class MonitorBoxTests(unittest.TestCase):
    def test_clamps_to_photo_and_keeps_ids_unique(self):
        box = MonitorBox(.9, -.2, .5, .5)
        self.assertGreaterEqual(box.y, 0)
        self.assertLessEqual(box.x+box.width, 1.0001)
        self.assertLessEqual(box.y+box.height, 1.0001)
        self.assertEqual(box.source, "manual")
        self.assertIsNone(box.confidence)
        self.assertNotEqual(box.id, MonitorBox(.1, .1, .2, .2).id)


class DetectionTests(unittest.TestCase):
    def test_odd_width_photo_is_read_with_row_padding(self):
        # 宽度乘 3 不是 4 的倍数时每行会补齐，检测不能因 reshape 失败而报错。
        from piccraft.surveillance.surveillance_detection import detect_faces
        image = QImage(1201, 901, QImage.Format.Format_RGB888)
        image.fill(QColor("#808080"))
        self.assertGreater(image.bytesPerLine(), image.width()*3)
        self.assertEqual(detect_faces(image), [])


class RenderTests(unittest.TestCase):
    def settings(self, **overrides):
        values = {"tone": "原色", "scan": 0, "magnifier": False, "warning": False,
                  "color": "#ff2020", "line": 3}
        values.update(overrides)
        return values

    def test_output_keeps_source_size_and_draws_accent(self):
        image = photo()
        output = render_surveillance(image, [MonitorBox(.3, .3, .3, .3)], self.settings())
        self.assertEqual(output.size(), image.size())
        colors = {output.pixelColor(x, y).name()
                  for x in range(0, 400, 2) for y in range(0, 300, 2)}
        self.assertIn("#ff2020", colors)

    def test_label_renders_at_most_four_lines(self):
        image = photo()
        five = MonitorBox(.3, .4, .2, .2, label="a\nb\nc\nd\ne")
        four = MonitorBox(.3, .4, .2, .2, label="a\nb\nc\nd")
        self.assertEqual(signature(render_surveillance(image, [five], self.settings())),
                         signature(render_surveillance(image, [four], self.settings())))

    def test_top_edge_label_stays_inside_photo(self):
        image = photo()
        box = MonitorBox(.05, .01, .2, .2, label="1\n2\n3\n4")
        output = render_surveillance(image, [box], self.settings())
        self.assertEqual(output.size(), image.size())
        self.assertEqual(sum(1 for y in range(0, 20) for x in range(0, 400)
                             if output.pixelColor(x, y).name() == "#ff2020") > 0, True)

    def test_auto_magnifiers_do_not_overlap(self):
        settings = self.settings(magnifier=True)
        boxes = [MonitorBox(.2, .2, .2, .2) for _ in range(3)]
        areas = [area for _, area in magnifier_placements(400, 300, boxes, settings)]
        self.assertEqual(len(areas), 3)
        for i, first in enumerate(areas):
            for second in areas[i+1:]:
                self.assertFalse(first.intersects(second))

    def test_manual_magnifier_position_is_used(self):
        box = MonitorBox(.2, .2, .2, .2, zoom_x=.1, zoom_y=.6)
        area = magnifier_placements(400, 300, [box], self.settings(magnifier=True))[0][1]
        self.assertAlmostEqual(area.left(), 40, delta=1)
        self.assertAlmostEqual(area.top(), 180, delta=1)
        self.assertAlmostEqual(area.width(), area.height(), delta=.01)

    def test_manual_magnifier_size_is_used(self):
        box = MonitorBox(.2, .2, .2, .2, zoom_x=.1, zoom_y=.1, zoom_size=.2)
        area = magnifier_placements(400, 300, [box], self.settings(magnifier=True))[0][1]
        self.assertAlmostEqual(area.width(), .2*300, delta=1)
        self.assertAlmostEqual(area.height(), .2*300, delta=1)


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.image = photo(600, 800)

    def test_label_is_limited_to_four_lines(self):
        editor = SurveillanceEditor(self.image, "sample.png", 2, "数码监控")
        try:
            box = MonitorBox(.2, .3, .3, .2)
            editor.monitor_preview.boxes.append(box)
            editor.monitor_preview.selected_id = box.id
            editor.sync_box_list()
            editor.label_edit.setPlainText("one\ntwo\nthree\nfour\nfive")
            self.assertEqual(box.label, "one\ntwo\nthree\nfour")
        finally:
            editor.close()

    def test_font_size_and_quick_color_reach_settings(self):
        editor = SurveillanceEditor(self.image, "sample.png", 2, "数码监控")
        try:
            editor.size_spin.setValue(14)
            editor.use_color(QColor("#19e63c"))
            self.assertEqual(editor.settings["font_size"], 14)
            self.assertEqual(editor.settings["font"], "Consolas")
            self.assertEqual(editor.settings["color"], "#19e63c")
            self.assertEqual(editor.monitor_preview.box_color.name(), "#19e63c")
        finally:
            editor.close()

    def test_parameter_wheel_scrolls_panel_not_slider(self):
        editor = SurveillanceEditor(self.image, "sample.png", 2, "数码监控")
        editor.show(); APP.processEvents()
        try:
            slider = editor.width_slider
            bar = editor.parameters_scroll.verticalScrollBar()
            editor.parameters_scroll.ensureWidgetVisible(slider)
            APP.processEvents()
            bar.setValue(0)
            before = slider.value()
            event = QWheelEvent(QPointF(10, 10), QPointF(slider.mapToGlobal(QPoint(10, 10))),
                                QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton,
                                Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
            QCoreApplication.sendEvent(slider, event)
            self.assertEqual(slider.value(), before)
            self.assertGreater(bar.value(), 0)
        finally:
            editor.close()

    def test_dragging_magnifier_stores_manual_position(self):
        editor = SurveillanceEditor(self.image, "sample.png", 2, "数码监控")
        editor.show(); APP.processEvents()
        try:
            preview = editor.monitor_preview
            box = MonitorBox(.1, .1, .2, .2)
            preview.boxes.append(box)
            area = magnifier_placements(preview.image.width(), preview.image.height(),
                                        preview.boxes, preview.settings)[0][1]
            start = preview.to_widget_rect(area).center().toPoint()
            target = start-QPoint(80, 60)
            start_image, target_image = preview.to_image(QPointF(start)), preview.to_image(QPointF(target))
            QTest.mousePress(preview, Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.NoModifier, start)
            QTest.mouseMove(preview, target)
            QTest.mouseRelease(preview, Qt.MouseButton.LeftButton,
                               Qt.KeyboardModifier.NoModifier, target)
            self.assertIsNotNone(box.zoom_x)
            self.assertAlmostEqual(box.zoom_x*preview.image.width(),
                                   area.left()+target_image.x()-start_image.x(), delta=2)
            self.assertAlmostEqual(box.zoom_y*preview.image.height(),
                                   area.top()+target_image.y()-start_image.y(), delta=2)
            editor.reset_magnifiers()
            self.assertIsNone(box.zoom_x)
            self.assertIsNone(box.zoom_y)
            self.assertIsNone(box.zoom_size)
        finally:
            editor.close()

    def test_dragging_magnifier_corner_resizes_it(self):
        editor = SurveillanceEditor(self.image, "sample.png", 2, "数码监控")
        editor.show(); APP.processEvents()
        try:
            preview = editor.monitor_preview
            box = MonitorBox(.1, .1, .2, .2)
            preview.boxes.append(box)
            area = magnifier_placements(preview.image.width(), preview.image.height(),
                                        preview.boxes, preview.settings)[0][1]
            corner = preview.to_widget_rect(area).bottomRight().toPoint()-QPoint(2, 2)
            target = corner+QPoint(30, 20)
            moved = preview.to_image(QPointF(target))
            expected = min(max(24.0, moved.x()-area.left(), moved.y()-area.top()),
                           min(preview.image.width(), preview.image.height())*.9)
            QTest.mousePress(preview, Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.NoModifier, corner)
            QTest.mouseMove(preview, target)
            QTest.mouseRelease(preview, Qt.MouseButton.LeftButton,
                               Qt.KeyboardModifier.NoModifier, target)
            self.assertIsNotNone(box.zoom_size)
            self.assertAlmostEqual(box.zoom_size*min(preview.image.width(), preview.image.height()),
                                   expected, delta=2)
            self.assertGreater(expected, area.width())
            editor.reset_magnifiers()
            self.assertIsNone(box.zoom_size)
        finally:
            editor.close()


class InvertTests(unittest.TestCase):
    def subject_mask(self, width=400, height=300):
        mask = QImage(width, height, QImage.Format.Format_Grayscale8)
        mask.fill(0)
        painter = QPainter(mask)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255))
        painter.drawEllipse(QRectF(120, 70, 160, 160))
        painter.end()
        return mask

    def settings(self, **overrides):
        values = {"tone": "原色", "scan": 0, "magnifier": False, "warning": False,
                  "color": "#ff2020", "line": 3, "layout": "监控取景器",
                  "invert": True, "subject_mask": self.subject_mask(), "symbols": "方块",
                  "block": 20, "gap": 0, "bg_blur": 0, "bg_color": "原色",
                  "bg_mask": False, "bg_tint": "#3050c0", "seed": 7}
        values.update(overrides)
        return values

    def test_subject_is_covered_with_accent_blocks(self):
        output = render_surveillance(photo(), [], self.settings())
        inside = sum(1 for x in range(140, 260, 2) for y in range(90, 210, 2)
                     if output.pixelColor(x, y).name() == "#ff2020")
        self.assertGreater(inside, 100)
        self.assertNotEqual(output.pixelColor(10, 10).name(), "#ff2020")

    def test_background_color_modes_change_output(self):
        image = photo()
        image.fill(QColor("#906030"))
        outputs = {name: signature(render_surveillance(image, [], self.settings(subject_mask=None, bg_color=name)))
                   for name in ("原色", "原色减淡", "黑白", "随机适配色")}
        self.assertEqual(len(set(outputs.values())), 4)

    def test_background_veil_darkens_photo(self):
        plain = render_surveillance(photo(), [], self.settings(subject_mask=None))
        veiled = render_surveillance(photo(), [], self.settings(subject_mask=None, bg_mask=True))
        self.assertLess(veiled.pixelColor(10, 10).lightness(), plain.pixelColor(10, 10).lightness())

    def test_ascii_and_code_styles_draw_glyphs(self):
        for style in ("ASCII 符号", "代码"):
            output = render_surveillance(photo(), [], self.settings(symbols=style, block=40))
            self.assertEqual(output.size(), photo().size())
            colors = {output.pixelColor(x, y).name()
                      for x in range(170, 231) for y in range(120, 181)}
            self.assertIn("#ff2020", colors)


class SubjectMaskTests(unittest.TestCase):
    def test_extracts_ellipse_inside_selected_box(self):
        image = QImage(260, 220, QImage.Format.Format_RGB32)
        image.fill(QColor("#1c1c1c"))
        painter = QPainter(image)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#e0e0e0"))
        painter.drawEllipse(QRectF(70, 40, 120, 150))
        painter.end()
        mask = extract_subject_mask(image, MonitorBox(.2, .12, .6, .76))
        self.assertEqual(mask.format(), QImage.Format.Format_Grayscale8)
        self.assertGreater(mask.pixelColor(130, 115).red(), 200)
        self.assertLess(mask.pixelColor(5, 5).red(), 40)

    def test_multiple_boxes_are_merged(self):
        image = QImage(260, 220, QImage.Format.Format_RGB32)
        image.fill(QColor("#1c1c1c"))
        painter = QPainter(image)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#e0e0e0"))
        painter.drawEllipse(QRectF(30, 30, 80, 80))
        painter.drawEllipse(QRectF(150, 110, 80, 80))
        painter.end()
        masks = [MonitorBox(.05, .05, .5, .55), MonitorBox(.55, .45, .4, .5)]
        combined, failed = extract_subject_masks(image, masks)
        self.assertEqual(failed, 0)
        self.assertGreater(combined.pixelColor(70, 70).red(), 200)
        self.assertGreater(combined.pixelColor(190, 150).red(), 200)
        self.assertLess(combined.pixelColor(5, 215).red(), 40)


class InvertEditorTests(unittest.TestCase):
    def test_controls_follow_invert_mode_and_reach_settings(self):
        editor = SurveillanceEditor(photo(), "sample.png", 2, "数码监控")
        try:
            self.assertFalse(editor.symbol_combo.isEnabled())
            editor.invert_check.setChecked(True)
            self.assertTrue(editor.symbol_combo.isEnabled())
            editor.symbol_combo.setCurrentText("ASCII 符号")
            editor.block_slider.setValue(34)
            editor.gap_slider.setValue(20)
            editor.bg_blur_slider.setValue(64)
            self.assertEqual(editor.settings["symbols"], "ASCII 符号")
            self.assertEqual(editor.settings["block"], 34)
            self.assertEqual(editor.settings["gap"], 20)
            self.assertEqual(editor.settings["bg_blur"], 64)
            editor.invert_check.setChecked(False)
            self.assertFalse(editor.symbol_combo.isEnabled())
        finally:
            editor.close()

    def test_extract_without_subject_box_explains_next_step(self):
        editor = SurveillanceEditor(photo(), "sample.png", 2, "数码监控")
        try:
            editor.extract_subject()
            self.assertIn("框选主体", editor.note.text())
            self.assertIsNone(editor._subject_worker)
        finally:
            editor.close()

    def test_selected_monitor_box_does_not_start_extraction(self):
        editor = SurveillanceEditor(photo(), "sample.png", 2, "数码监控")
        try:
            box = MonitorBox(.1, .1, .8, .8)
            editor.monitor_preview.boxes.append(box)
            editor.monitor_preview.selected_id = box.id
            editor.extract_subject()
            self.assertIn("框选主体", editor.note.text())
            self.assertIsNone(editor._subject_worker)
        finally:
            editor.close()

    def test_independent_subject_box_is_used_for_extraction(self):
        editor = SurveillanceEditor(photo(), "sample.png", 2, "数码监控")
        try:
            editor.monitor_preview.begin_subject()
            self.assertTrue(editor.monitor_preview.subject_mode)
            self.assertEqual(editor.monitor_preview.edit_mode, "select")
            editor.monitor_preview.subject_rects.append(QRectF(.2, .15, .6, .7))
            # 即使选中了别的监控框，提取范围也只取独立主体框。
            monitor = MonitorBox(.05, .05, .9, .9)
            editor.monitor_preview.boxes.append(monitor)
            editor.monitor_preview.selected_id = monitor.id
            boxes = editor.subject_boxes()
            self.assertEqual(len(boxes), 1)
            self.assertAlmostEqual(boxes[0].x, .2)
            self.assertAlmostEqual(boxes[0].y, .15)
            self.assertAlmostEqual(boxes[0].width, .6)
            self.assertAlmostEqual(boxes[0].height, .7)
        finally:
            editor.close()

    def test_multiple_subject_boxes_are_kept_and_cleared(self):
        editor = SurveillanceEditor(photo(), "sample.png", 2, "数码监控")
        try:
            monitor = MonitorBox(.1, .1, .5, .5)
            editor.monitor_preview.boxes.append(monitor)
            editor.monitor_preview.subject_rects.extend(
                [QRectF(.2, .15, .6, .7), QRectF(.05, .05, .2, .3)])
            self.assertEqual(len(editor.subject_boxes()), 2)
            editor.clear_subject()
            self.assertEqual(editor.monitor_preview.subject_rects, [])
            self.assertEqual(editor.subject_boxes(), [])
            self.assertEqual(editor.monitor_preview.boxes, [monitor])
        finally:
            editor.close()


if __name__ == "__main__":
    unittest.main()
