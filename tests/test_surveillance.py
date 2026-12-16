"""数码监控的框数据、渲染与编辑交互回归检查。"""

import unittest

from PySide6.QtCore import QCoreApplication, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from piccraft.surveillance.surveillance import MonitorBox, magnifier_placements, render_surveillance
from piccraft.surveillance.surveillance_editor import SurveillanceEditor
from piccraft.surveillance.surveillance_invert import apply_invert_effect, extract_subject_mask, extract_subject_masks


APP = QApplication.instance() or QApplication([])


def photo(width=400, height=300):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#808080"))
    return image


def signature(image):
    converted = image.convertToFormat(QImage.Format.Format_RGB32)
    return bytes(converted.constBits())


def striped_photo():
    image = photo()
    painter = QPainter(image)
    for x in range(0, image.width(), 8):
        painter.fillRect(x, 0, 4, image.height(), QColor("white"))
    painter.end()
    return image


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

    def test_auto_inset_follows_its_box_at_both_resolutions(self):
        box = MonitorBox(.12, .24, .16, .32)
        for x in (.12, .82):
            box.x = x
            positions = []
            for width, height in ((1000, 600), (3000, 1800)):
                area = magnifier_placements(width, height, [box], {})[0][1]
                rect = QRectF(box.x*width, box.y*height, box.width*width, box.height*height)
                self.assertFalse(area.intersects(rect))
                self.assertLess((area.center()-rect.center()).manhattanLength(), width*.19)
                self.assertTrue(QRectF(0, 0, width, height).contains(area))
                positions.append(area.center() / width)
            self.assertLess((positions[0]-positions[1]).manhattanLength(), 1e-6)

    def test_auto_insets_avoid_later_boxes_and_reserved_manual_position(self):
        first = MonitorBox(.35, .3, .14, .4)
        free = magnifier_placements(1000, 600, [first], {})[0][1]
        manual = MonitorBox(.77, .12, first.width, first.height, zoom_x=free.x()/1000, zoom_y=free.y()/600,
                            zoom_size=max(free.width(), free.height())/600)
        boxes = [first, manual]
        auto, pinned = magnifier_placements(1000, 600, boxes, {})
        self.assertFalse(auto[1].intersects(free))
        self.assertEqual(pinned[1], free)
        other = MonitorBox(auto[1].x()/1000, auto[1].y()/600, auto[1].width()/1000, auto[1].height()/600)
        boxes.append(other)
        areas = magnifier_placements(1000, 600, boxes, {})
        self.assertEqual([b for b, _ in areas], boxes)
        occupied = [QRectF(b.x*1000, b.y*600, b.width*1000, b.height*600) for b in boxes]
        for _, area in areas:
            self.assertFalse(any(area.intersects(rect) for rect in occupied))
            occupied.append(area)

    def test_no_space_never_covers_another_monitor_box(self):
        boxes = [MonitorBox(0, 0, .5, 1), MonitorBox(.5, 0, .5, 1)]
        self.assertEqual(magnifier_placements(400, 300, boxes, {}), [])
        self.assertEqual(render_surveillance(photo(), boxes, {}).size(), photo().size())

    def test_manual_magnifier_position_is_used(self):
        box = MonitorBox(.2, .2, .2, .2, zoom_x=.1, zoom_y=.6)
        area = magnifier_placements(400, 300, [box], self.settings(magnifier=True))[0][1]
        self.assertAlmostEqual(area.left(), 40, delta=1)
        self.assertAlmostEqual(area.top(), 180, delta=1)
        self.assertAlmostEqual(area.width()/area.height(), 80/60)

    def test_manual_magnifier_size_is_used(self):
        box = MonitorBox(.2, .2, .2, .2, zoom_x=.1, zoom_y=.1, zoom_size=.2)
        area = magnifier_placements(400, 300, [box], self.settings(magnifier=True))[0][1]
        self.assertAlmostEqual(area.width(), .2*300, delta=1)
        self.assertAlmostEqual(area.height(), 45, delta=1)

    def test_auto_and_pinned_insets_keep_pixel_aspect_when_box_changes(self):
        for width, height in ((1000, 625), (3200, 2000), (600, 1000)):
            for pinned in (False, True):
                box = MonitorBox(.15, .15, .2, .2)
                if pinned:
                    box.zoom_x, box.zoom_y, box.zoom_size = .98, .98, .25
                for w, h in ((.5, .08), (.06, .6), (.2, .2), (120/width, 120/height)):
                    with self.subTest(resolution=(width, height), pinned=pinned, box=(w, h)):
                        box.width, box.height = w, h
                        area = magnifier_placements(width, height, [box], {})[0][1]
                        self.assertAlmostEqual(area.width()/area.height(), (w*width)/(h*height))
                        self.assertTrue(QRectF(0, 0, width, height).contains(area))
                        if pinned:
                            self.assertAlmostEqual(max(area.width(), area.height()), min(width, height)*.25)

    def test_larger_slider_values_never_shrink_the_inset(self):
        box = MonitorBox(.35, .3, .3, .4)
        previous = 0
        for value in range(4, 91):
            box.zoom_size = value / 100
            area = magnifier_placements(1000, 750, [box], {})[0][1]
            self.assertGreaterEqual(area.width(), previous)
            self.assertFalse(area.intersects(QRectF(350, 225, 300, 300)))
            previous = area.width()
        self.assertGreater(previous, .43 * 750)

    def test_crowded_layout_shrinks_both_dimensions_together(self):
        box = MonitorBox(0, 0, .9, .8, zoom_size=.7)
        area = magnifier_placements(1000, 600, [box], {})[0][1]
        self.assertLess(area.width(), .7*600)
        self.assertAlmostEqual(area.width()/area.height(), 900/480)
        self.assertFalse(area.intersects(QRectF(0, 0, 900, 480)))

    def test_circle_in_wide_crop_remains_round_in_rendered_inset(self):
        image = photo(800, 600)
        painter = QPainter(image)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("white"))
        painter.drawEllipse(QRectF(160, 170, 80, 80))
        painter.end()
        box = MonitorBox(.1, .25, .3, .2, zoom_x=.55, zoom_y=.33, zoom_size=.3)
        output = render_surveillance(image, [box], self.settings(magnifier=True))
        # 240×120 的选区缩至 180×90，直径 80 的圆应变成直径 60 的圆。
        horizontal = sum(output.pixelColor(x, 243).green() > 190 for x in range(440, 620))
        vertical = sum(output.pixelColor(530, y).green() > 190 for y in range(198, 288))
        self.assertAlmostEqual(horizontal, 60, delta=2)
        self.assertAlmostEqual(vertical, 60, delta=2)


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
            editor.discard_and_close()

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
            editor.discard_and_close()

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
            editor.discard_and_close()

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
            # 初始位置随监控框变化，拖向照片中心以保证目标仍在画内。
            target = preview.image_rect().center().toPoint()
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
            editor.discard_and_close()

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
            QTest.mousePress(preview, Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.NoModifier, corner)
            QTest.mouseMove(preview, target)
            QTest.mouseRelease(preview, Qt.MouseButton.LeftButton,
                               Qt.KeyboardModifier.NoModifier, target)
            self.assertIsNotNone(box.zoom_size)
            resized = magnifier_placements(preview.image.width(), preview.image.height(),
                                           preview.boxes, preview.settings)[0][1]
            self.assertEqual(resized.topLeft(), area.topLeft())
            self.assertGreater(resized.width(), area.width())
            self.assertGreater(resized.height(), area.height())
            self.assertAlmostEqual(resized.width()/resized.height(), 600/800)
            self.assertAlmostEqual(resized.height(), box.zoom_size*preview.image.width())
            self.assertEqual(editor.magnifier_slider.value(), round(box.zoom_size*100))
            editor.reset_magnifiers()
            self.assertIsNone(box.zoom_size)
        finally:
            editor.discard_and_close()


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

    def test_no_blur_without_subject_including_erased_mask(self):
        image = striped_photo()
        erased = QImage(101, 75, QImage.Format.Format_Grayscale8)
        erased.fill(0)
        for mask in (None, QImage(), erased):
            clear = self.settings(subject_mask=mask, bg_blur=0)
            blurred = dict(clear, bg_blur=100)
            self.assertEqual(render_surveillance(image, [], clear), render_surveillance(image, [], blurred))

    def test_blur_changes_only_background_with_transparent_symbol_gaps(self):
        image = striped_photo()
        mask = self.subject_mask().scaled(200, 150)
        settings = self.settings(subject_mask=mask, subject_base=False, gap=60, bg_grain=False)
        clear = apply_invert_effect(image, settings)
        blurred = apply_invert_effect(image, dict(settings, bg_blur=65))
        self.assertEqual(clear.copy(165, 115, 70, 70), blurred.copy(165, 115, 70, 70))
        self.assertNotEqual(clear.copy(10, 110, 70, 70), blurred.copy(10, 110, 70, 70))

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
    def test_blur_waits_for_extraction_and_stops_on_clear(self):
        editor = SurveillanceEditor(striped_photo(), "sample.png", 2, "数码监控")
        self.addCleanup(editor.discard_and_close)
        editor.invert_check.setChecked(True)
        editor.bg_blur_slider.setValue(78)

        def backgrounds():
            return [picture.copy(20, picture.height()//2, 60, 50)
                    for picture in (editor.preview.effect_image(), editor.image_for_export())]

        initial = backgrounds()
        editor.preview.subject_rects.append(QRectF(.25, .2, .5, .6))
        editor.subject_box_changed()
        editor._subject_request = editor._subject_signature(editor.preview.subject_rects)
        self.assertEqual(backgrounds(), initial)
        mask = QImage(400, 300, QImage.Format.Format_Grayscale8)
        mask.fill(0)
        painter = QPainter(mask)
        painter.fillRect(120, 80, 160, 140, QColor("white"))
        painter.end()
        editor._subject_extracted((mask, 0))
        for clear, blurred in zip(initial, backgrounds()):
            self.assertNotEqual(clear, blurred)
        editor.clear_subject_button.click()
        self.assertEqual(backgrounds(), initial)
        self.assertEqual(editor.settings["bg_blur"], 78)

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
            editor.discard_and_close()

    def test_extract_without_subject_box_explains_next_step(self):
        editor = SurveillanceEditor(photo(), "sample.png", 2, "数码监控")
        try:
            editor.extract_subject()
            self.assertIn("框选主体", editor.note.text())
            self.assertIsNone(editor._subject_worker)
        finally:
            editor.discard_and_close()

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
            editor.discard_and_close()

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
            editor.discard_and_close()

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
            editor.discard_and_close()


if __name__ == "__main__":
    unittest.main()
