"""区域约束、独立图案编辑及缩放坐标的回归检查。"""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from piccraft.common.editor import ImagePreview
from piccraft.hollow.hollow import HollowSettings, ManualCutout, canvas_geometry, cutout_instances, cutout_paths, render_hollow
from piccraft.hollow.hollow_editor import HollowEditor


APP = QApplication.instance() or QApplication([])


class InteractionTests(unittest.TestCase):
    def setUp(self):
        self.image = QImage(600,800,QImage.Format.Format_RGB32)
        self.image.fill(QColor("#c5d6e8"))

    def test_balanced_layout_reaches_edges(self):
        bounds = [path.boundingRect() for path in cutout_paths(600,800,HollowSettings(seed=42,count=60))]
        self.assertLess(min(rect.left() for rect in bounds),30)
        self.assertGreater(max(rect.right() for rect in bounds),570)
        self.assertLess(min(rect.top() for rect in bounds),40)
        self.assertGreater(max(rect.bottom() for rect in bounds),760)

    def test_source_and_target_region_constraints(self):
        for side in ("左","右","上","下"):
            settings = HollowSettings(distribution="集中镂空",placement="随机散落",side=side,
                                      source_region=(.2,.3,.25,.2),target_region=(.5,.2,.2,.3),count=30)
            _,origin,panel = canvas_geometry(600,800,settings)
            source_area = QRectF(origin.x()+120,origin.y()+240,150,160).adjusted(-.01,-.01,.01,.01)
            target_area = QRectF(panel.x()+panel.width()*.5,panel.y()+panel.height()*.2,
                                 panel.width()*.2,panel.height()*.3).adjusted(-.01,-.01,.01,.01)
            _,scene = render_hollow(self.image,settings,with_layout=True)
            self.assertEqual(len(scene),30)
            for item in scene:
                self.assertTrue(source_area.contains(item.source.boundingRect()))
                self.assertTrue(target_area.contains(item.destination.boundingRect()))

    def test_delete_preserves_other_positions_and_manual_aspect(self):
        manual = ManualCutout("manual:one",(.3,.2,.4,.1),"圆点")
        settings = HollowSettings(placement="随机散落",manual=(manual,),shape="圆点")
        instances = list(cutout_instances(600,800,settings))
        rect = instances[-1].path.boundingRect()
        self.assertAlmostEqual(rect.width(),rect.height())
        self.assertAlmostEqual(rect.height(),80)
        _,before = render_hollow(self.image,settings,with_layout=True)
        _,after = render_hollow(self.image,replace(settings,excluded=("auto:4",)),with_layout=True)
        self.assertEqual(len(after),len(before)-1)
        originals = {item.key:item for item in before}
        for item in after:
            self.assertEqual(item.source,originals[item.key].source)
            self.assertEqual(item.destination,originals[item.key].destination)

    def test_region_selection_is_atomic_and_cancelable(self):
        editor = HollowEditor(self.image,"sample.png",0,"镂空拼接")
        try:
            editor.restore_panel()
            editor.refresh_distribution("集中镂空")
            editor.placement_combo.setCurrentIndex(1)
            editor.choose_regions()
            photo,panel = editor.visible_rects()
            editor.accept_rectangle(QRectF(photo.x()+60,photo.y()+80,120,160))
            self.assertEqual(editor._interaction,"target-region")
            self.assertIsNone(editor.settings.source_region)
            editor.cancel_operation()
            self.assertIsNone(editor.settings.source_region)
            editor.choose_regions()
            editor.accept_rectangle(QRectF(photo.x()+60,photo.y()+80,120,160))
            editor.accept_rectangle(QRectF(panel.x()+60,panel.y()+80,120,160))
            self.assertEqual(editor.settings.source_region,(.1,.1,.2,.2))
            self.assertEqual(editor.settings.target_region,(.1,.1,.2,.2))
            editor.placement_combo.setCurrentIndex(0)
            editor.choose_regions()
            photo,_ = editor.visible_rects()
            editor.accept_rectangle(QRectF(photo.x(),photo.y(),300,400))
            self.assertIsNone(editor._interaction)
            self.assertEqual(editor.settings.source_region,(0.,0.,.5,.5))
        finally:
            editor.timer.stop();editor.discard_and_close()

    def test_manual_add_delete_undo_and_export(self):
        editor = HollowEditor(self.image,"sample.png",0,"镂空拼接")
        try:
            editor.restore_panel()
            editor.begin_add()
            editor.accept_rectangle(QRectF(60,80,120,160))
            editor.render_preview()
            self.assertEqual(len(editor.settings.manual),1)
            key = editor.settings.manual[0].key
            item = next(item for item in editor.scene if item.key == key)
            editor.begin_delete()
            editor.delete_at(item.destination.boundingRect().center())
            self.assertIn(key,editor.settings.excluded)
            editor.undo_manual()
            self.assertNotIn(key,editor.settings.excluded)
            expected = editor.image_for_export()
            editor.preview.zoom_by(2)
            editor.preview.pan = QPointF(20,30)
            self.assertEqual(expected,editor.image_for_export())
            with TemporaryDirectory() as folder:
                destination = str(Path(folder)/"edited.png")
                with patch.object(QFileDialog,"getSaveFileName",return_value=(destination,"")):
                    editor.export_image()
                actual = QImage(destination).convertToFormat(expected.format())
                self.assertEqual(actual,expected)
            editor.undo_manual()
            self.assertFalse(editor.settings.manual)
        finally:
            editor.timer.stop();editor.discard_and_close()

    def test_unlock_suppresses_all_crop_dialogs(self):
        editor = HollowEditor(self.image,"sample.png",0,"镂空拼接")
        try:
            editor.restore_panel()
            editor.crop_lock.setChecked(False)
            for value in (90,80,70,60):
                editor.ratio_slider.setValue(value)
                self.assertEqual(editor.settings.ratio,value)
                self.assertIsNone(editor._ratio_dialog)
            editor.ratio_slider.setValue(80)
            self.assertIsNone(editor._ratio_dialog)
            self.assertEqual(editor.settings.ratio,60)
        finally:
            editor.timer.stop();editor.discard_and_close()

    def test_actual_mouse_selection_pan_and_zoom_coordinates(self):
        preview = ImagePreview(self.image)
        preview.resize(800,600);preview.show();APP.processEvents()
        try:
            preview.zoom_by(1.5)
            preview.pan = QPointF(20,-15)
            rect = QRectF(150,250,100,100)
            displayed = preview.to_widget_rect(rect)
            chosen = []
            preview.rectangleSelected.connect(chosen.append)
            preview.set_tool("rect",QRectF(0,0,600,800))
            start,end = displayed.topLeft().toPoint(),displayed.bottomRight().toPoint()
            QTest.mousePress(preview,Qt.MouseButton.LeftButton,pos=start)
            QTest.mouseMove(preview,end)
            QTest.mouseRelease(preview,Qt.MouseButton.LeftButton,pos=end)
            self.assertEqual(len(chosen),1)
            self.assertAlmostEqual(chosen[0].width(),100,delta=3)
            self.assertAlmostEqual(chosen[0].x(),150,delta=3)
            previous = QPointF(preview.pan)
            point = preview.image_rect().center().toPoint()
            QTest.mousePress(preview,Qt.MouseButton.LeftButton,pos=point)
            QTest.mouseMove(preview,point+QPoint(20,10))
            QTest.mouseRelease(preview,Qt.MouseButton.LeftButton,pos=point+QPoint(20,10))
            self.assertNotEqual(previous,preview.pan)
            preview.fit_view()
            self.assertEqual(preview.zoom,1.)
            self.assertEqual(preview.pan,QPointF())
        finally:
            preview.close()

    def test_manual_shape_text_and_font_follow_global_selection(self):
        manual = ManualCutout("manual:one",(.2,.2,.3,.2),"圆点")
        first = HollowSettings(count=0,manual=(manual,),shape="圆点")
        circle = list(cutout_instances(600,800,first))[0]
        text = list(cutout_instances(600,800,replace(first,shape="文字",text="F",font_family="Arial")))[0]
        changed_text = list(cutout_instances(600,800,replace(first,shape="文字",text="LOVE",font_family="Georgia")))[0]
        self.assertEqual(circle.key,text.key)
        self.assertEqual(text.shape,"文字")
        self.assertNotEqual(circle.path,text.path)
        self.assertNotEqual(text.path,changed_text.path)
        self.assertTrue(QRectF(120,160,180,160).adjusted(-.01,-.01,.01,.01).contains(text.path.boundingRect()))

    def test_balanced_shape_switch_preserves_source_and_fragment_centers(self):
        from piccraft.hollow.icon_shapes import asset_names
        for placement in ("对称镂空","随机散落"):
            for overlap in (True,False):
                settings = HollowSettings(seed=42,count=30,placement=placement,allow_overlap=overlap,shape="圆点")
                _,original = render_hollow(self.image,settings,with_layout=True)
                reference = {item.key:item for item in original}
                for name in ["爱心","水滴","音符","星星","文字"]+asset_names()[:5]:
                    _,scene = render_hollow(self.image,replace(settings,shape=name,text="LOVE"),with_layout=True)
                    for item in scene:
                        if item.key not in reference:
                            continue
                        for first,second in ((item.source,reference[item.key].source),
                                             (item.destination,reference[item.key].destination)):
                            self.assertAlmostEqual(first.boundingRect().center().x(),second.boundingRect().center().x(),places=4)
                            self.assertAlmostEqual(first.boundingRect().center().y(),second.boundingRect().center().y(),places=4)

    def test_hiding_fragment_preserves_hole_and_other_positions(self):
        for side in ("左","右","上","下"):
            for placement in ("对称镂空","随机散落"):
                settings = HollowSettings(side=side,placement=placement,count=8,shape="圆点")
                original,scene = render_hollow(self.image,settings,with_layout=True)
                key = scene[0].key
                hidden,changed = render_hollow(self.image,replace(settings,hidden_fragments=(key,)),with_layout=True)
                _,origin,_ = canvas_geometry(600,800,settings)
                self.assertEqual(original.copy(int(origin.x()),int(origin.y()),600,800),
                                 hidden.copy(int(origin.x()),int(origin.y()),600,800))
                self.assertEqual(len(scene),len(changed))
                self.assertTrue(changed[0].destination.isEmpty())
                for before,after in zip(scene[1:],changed[1:]):
                    self.assertEqual(before.source,after.source)
                    self.assertEqual(before.destination,after.destination)

    def test_hide_fragment_click_undo_and_export(self):
        editor = HollowEditor(self.image,"sample.png",0,"镂空拼接")
        try:
            editor.restore_panel()
            editor.change_setting(count=1,shape="圆点")
            editor.begin_hide_fragment()
            item = editor.scene[0]
            editor.delete_at(item.source.boundingRect().center())
            self.assertFalse(editor.settings.hidden_fragments)
            editor.delete_at(item.destination.boundingRect().center())
            self.assertEqual(editor.settings.hidden_fragments,(item.key,))
            self.assertFalse(editor.settings.excluded)
            self.assertEqual(len(editor.scene),1)
            self.assertTrue(editor.scene[0].destination.isEmpty())
            expected = editor.image_for_export()
            with TemporaryDirectory() as folder:
                output = str(Path(folder)/"hidden.png")
                with patch.object(QFileDialog,"getSaveFileName",return_value=(output,"")):
                    editor.export_image()
                self.assertEqual(QImage(output).convertToFormat(expected.format()),expected)
            editor.undo_manual()
            editor.render_preview()
            self.assertFalse(editor.settings.hidden_fragments)
            self.assertFalse(editor.scene[0].destination.isEmpty())
        finally:
            editor.timer.stop();editor.discard_and_close()

    def test_no_overlap_on_both_sides_and_crowded_region(self):
        for placement in ("对称镂空","随机散落"):
            settings = HollowSettings(allow_overlap=False,count=60,scale=170,placement=placement)
            _,scene = render_hollow(self.image,settings,with_layout=True)
            self.assertGreater(len(scene),0)
            for i,item in enumerate(scene):
                for other in scene[:i]:
                    for left,right in ((item.source,other.source),(item.destination,other.destination)):
                        overlap = left.boundingRect().intersected(right.boundingRect())
                        self.assertLessEqual(max(0,overlap.width())*max(0,overlap.height()),1e-6)
        crowded = HollowSettings(allow_overlap=False,count=60,scale=200,distribution="集中镂空",source_region=(.2,.2,.08,.08))
        _,scene = render_hollow(self.image,crowded,with_layout=True)
        self.assertLess(len(scene),60)
        self.assertGreater(len(scene),0)

    def test_wheel_scrolls_panel_without_changing_controls(self):
        editor = HollowEditor(self.image,"sample.png",0,"镂空拼接")
        editor.show();APP.processEvents()
        try:
            bar = editor.parameters_scroll.verticalScrollBar()
            for widget in (editor.size_slider,editor.ratio_slider,editor.shape_combo,editor.overlap_combo):
                bar.setValue(0)
                before = editor.settings
                widget.setFocus()
                event = QWheelEvent(QPointF(10,10),QPointF(widget.mapToGlobal(QPoint(10,10))),
                                    QPoint(),QPoint(0,-120),Qt.MouseButton.NoButton,
                                    Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
                QCoreApplication.sendEvent(widget,event)
                self.assertGreater(bar.value(),0)
                self.assertEqual(editor.settings,before)
        finally:
            editor.timer.stop();editor.discard_and_close()

    def test_open_shape_list_scrolls_without_moving_parameters(self):
        editor = HollowEditor(self.image,"sample.png",0,"镂空拼接")
        editor.show();APP.processEvents()
        try:
            combo = editor.shape_combo
            editor.parameters_scroll.ensureWidgetVisible(combo)
            combo.showPopup()
            QTest.qWait(250)
            view = combo.view()
            self.assertTrue(view.isVisible())
            viewport = view.viewport()
            panel_bar = editor.parameters_scroll.verticalScrollBar()
            panel_bar.setValue(0)
            list_bar = view.verticalScrollBar()
            list_bar.setValue(0)
            self.assertGreater(list_bar.maximum(),0)
            before = editor.settings
            point = viewport.rect().center()
            event = QWheelEvent(QPointF(point),QPointF(viewport.mapToGlobal(point)),
                                QPoint(),QPoint(0,-120),Qt.MouseButton.NoButton,
                                Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
            QCoreApplication.sendEvent(viewport,event)
            self.assertGreater(list_bar.value(),0)
            self.assertEqual(panel_bar.value(),0)
            self.assertEqual(editor.settings,before)
            combo.hidePopup()
        finally:
            editor.timer.stop();editor.discard_and_close()


if __name__ == "__main__":
    unittest.main()
