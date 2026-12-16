"""涂抹蒙版的连续笔画、撤销、缩放坐标、应用与取消检查。"""
import unittest
import time
from PySide6.QtCore import QPointF,QRectF,QSize,Qt,QThread
from PySide6.QtGui import QColor,QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from piccraft.surveillance.mask_refinement import MaskDocument,MaskRefinementDialog
from piccraft.surveillance.surveillance_editor import SurveillanceEditor
from piccraft.surveillance.surveillance_invert import apply_invert_effect

APP=QApplication.instance() or QApplication([])


def photo():
    image=QImage(400,300,QImage.Format.Format_RGB32);image.fill(QColor('#808080'));return image


class MaskRefinementTests(unittest.TestCase):
    def test_closing_waits_asynchronously_for_running_worker(self):
        from shiboken6 import isValid
        editor=SurveillanceEditor(photo(),'sample.png',2,'数码监控');editor.show()
        worker=QThread(editor);editor._subject_worker=worker;worker.start()
        try:
            editor.close()
            editor._back_dialog.button(QMessageBox.StandardButton.No).click()
            self.assertFalse(editor._close_pending)
            self.assertFalse(worker.isInterruptionRequested())
            self.assertTrue(editor.isEnabled())
            editor.close()
            editor._back_dialog.button(QMessageBox.StandardButton.Yes).click()
            self.assertTrue(editor._close_pending)
            self.assertFalse(editor.isEnabled())
            self.assertTrue(worker.isInterruptionRequested())
        finally:
            worker.quit()
            worker.wait(3000)
        deadline=time.monotonic()+3
        while isValid(editor) and editor.isVisible() and time.monotonic()<deadline:QTest.qWait(30)
        self.assertTrue(not isValid(editor) or not editor.isVisible())

    def test_continuous_add_erase_and_stroke_undo(self):
        doc=MaskDocument(QSize(400,300))
        doc.begin(QPointF(.2,.5),.1,True);doc.stroke(QPointF(.8,.5),.1,True);doc.end()
        self.assertTrue(all(doc.pixels[150,x]==255 for x in range(80,321)))
        doc.begin(QPointF(.5,.5),.1,False);doc.end()
        self.assertEqual(doc.pixels[150,200],0)
        doc.undo();self.assertEqual(doc.pixels[150,200],255)
        doc.undo();self.assertEqual(doc.pixels.max(),0)

    def test_restore_is_undoable_and_memory_is_bounded(self):
        model=QImage(400,300,QImage.Format.Format_Grayscale8);model.fill(255)
        doc=MaskDocument(QSize(400,300),model,model)
        doc.begin(QPointF(.5,.5),.1,False);doc.end()
        doc.restore();self.assertEqual(doc.pixels[150,200],255)
        doc.undo();self.assertEqual(doc.pixels[150,200],0)
        for _ in range(20):doc.begin(QPointF(.1,.1),.05,True);doc.end()
        self.assertEqual(len(doc.history),12)
        large=MaskDocument(QSize(8000,6000))
        self.assertEqual((large.width,large.height),(1600,1200))

    def test_brush_tracks_zoomed_and_panned_coordinates(self):
        dialog=MaskRefinementDialog(photo(),None,None);dialog.show();APP.processEvents()
        try:
            canvas=dialog.canvas;canvas.zoom_by(1.8);canvas.pan+=QPointF(35,-20);canvas.update()
            target=QRectF(canvas.image.width()*.5,canvas.image.height()*.5,1,1)
            point=canvas.to_widget_rect(target).center().toPoint()
            QTest.mouseClick(canvas,Qt.MouseButton.LeftButton,pos=point)
            self.assertEqual(dialog.document.pixels[150,200],255)
            dialog.mode_buttons['erase'].click()
            QTest.mouseClick(canvas,Qt.MouseButton.LeftButton,pos=point)
            self.assertEqual(dialog.document.pixels[150,200],0)
            dialog.undo_button.click();self.assertEqual(dialog.document.pixels[150,200],255)
            QTest.keyClick(canvas,Qt.Key.Key_Escape)
            self.assertEqual(canvas.mode,'pan');self.assertTrue(dialog.mode_buttons['pan'].isChecked())
        finally:dialog.close()

    def test_editor_apply_and_cancel_preserve_original_and_update_export(self):
        image=photo();original=image.copy()
        editor=SurveillanceEditor(image,'sample.png',2,'数码监控');editor.show()
        editor.invert_check.setChecked(True)
        try:
            editor.refine_subject();dialog=editor._mask_dialog
            dialog.document.begin(QPointF(.5,.5),.2,True);dialog.document.end();dialog.reject()
            self.assertIsNone(editor.settings['subject_mask'])
            before=editor.image_for_export()
            editor.refine_subject();dialog=editor._mask_dialog
            dialog.document.begin(QPointF(.5,.5),.2,True);dialog.document.end();dialog.accept()
            self.assertIsNone(editor._mask_dialog)
            self.assertEqual(editor.settings['subject_mask'].pixelColor(200,150).red(),255)
            self.assertNotEqual(before,editor.image_for_export())
            self.assertTrue(editor.clear_subject_button.isEnabled())
            editor.clear_subject_button.click()
            self.assertEqual(before,editor.image_for_export())
            self.assertEqual(image,original)
        finally:editor.discard_and_close();APP.processEvents()

    def test_symbols_do_not_cover_erased_pixels(self):
        mask=QImage(400,300,QImage.Format.Format_Grayscale8);mask.fill(0)
        # 大网格内只保留一小块选区，网格其余区域必须露出背景。
        for y in range(140,160):
            for x in range(190,210):mask.setPixelColor(x,y,QColor('white'))
        settings=dict(subject_mask=mask,block=50,gap=0,bg_blur=0,bg_color='原色',bg_grain=False,
                      bg_mask=False,subject_base=False,color='#ff0000')
        output=apply_invert_effect(photo(),settings)
        self.assertEqual(output.pixelColor(180,150).name(),'#808080')


if __name__=='__main__':unittest.main()
