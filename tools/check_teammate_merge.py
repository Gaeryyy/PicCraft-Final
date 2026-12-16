"""从主页打开队友模式，验证实际文件导出和返回确认。"""
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from piccraft.app import HomeWindow,STYLE
from PySide6.QtCore import QRectF,Qt
from PySide6.QtGui import QColor,QImage,QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox
from piccraft.surveillance.surveillance import MonitorBox, magnifier_placements


def main():
    app=QApplication([]);app.setStyle('Fusion');app.setStyleSheet(STYLE)
    image=QImage(640,480,QImage.Format.Format_RGB32);image.fill(QColor('#5588bb'))
    painter=QPainter(image);painter.setPen(Qt.PenStyle.NoPen);painter.setBrush(QColor('#eeeeee'))
    painter.drawEllipse(QRectF(220,120,200,260));painter.end()
    home=HomeWindow();home.source_image=image;home.image_path=Path('sample.png');home.show()
    try:
        with tempfile.TemporaryDirectory() as folder:
            for index in (2,3,4):
                home.select_mode(index);app.processEvents()
                editor=next(e for e in home.editors if e.mode_index==index)
                if index==2:
                    assert not editor.delete_button.isEnabled() and not editor.label_edit.isEnabled()
                    editor.detect_button.click()
                    deadline=time.monotonic()+30
                    while editor._detection_worker is not None and time.monotonic()<deadline:QTest.qWait(30)
                    assert editor._detection_worker is None and '不可用' not in editor.note.text()
                    box=MonitorBox(.2,.2,.42,.28)
                    editor.monitor_preview.boxes.append(box);editor.monitor_preview.selected_id=box.id
                    editor.sync_box_list()
                    editor.label_edit.setPlainText('OBJECT\n100% HUMAN')
                    assert box.label=='OBJECT\n100% HUMAN'
                    for source in (editor.monitor_preview.image, image):
                        areas = magnifier_placements(source.width(), source.height(),
                                                     editor.monitor_preview.boxes, editor.settings)
                        inset = next(area for target, area in areas if target is box)
                        assert abs(inset.width()/inset.height() - 2) < 1e-6
                    editor.invert_check.setChecked(True)
                    editor.monitor_preview.subject_rects.append(QRectF(.28,.15,.45,.72))
                    editor.subject_box_changed();editor.extract_button.click()
                    deadline=time.monotonic()+30
                    while editor._subject_worker is not None and time.monotonic()<deadline:QTest.qWait(30)
                    assert editor._subject_worker is None and editor.settings['subject_mask'] is not None
                    assert editor.settings['subject_mask'].pixelColor(320,250).red()>128
                    editor.refine_button.click();dialog=editor._mask_dialog;QTest.qWait(80)
                    dialog.mode_buttons['erase'].click();dialog.canvas.zoom_by(1.3)
                    point=dialog.canvas.to_widget_rect(QRectF(dialog.canvas.image.width()/2,
                                                        dialog.canvas.image.height()/2,1,1)).center().toPoint()
                    QTest.mouseClick(dialog.canvas,Qt.MouseButton.LeftButton,pos=point)
                    assert dialog.document.pixels[240,320]==0
                    dialog.grab().save(str(ROOT/'.venv/subject-brush-ui.png'))
                    dialog.accept();QTest.qWait(30)
                    assert editor.settings['subject_mask'].pixelColor(320,240).red()==0
                    assert editor._automatic_subject_mask.pixelColor(320,240).red()>128
                    for number,section in enumerate(editor.parameter_sections):
                        editor.parameters_scroll.ensureWidgetVisible(section);QTest.qWait(60)
                        editor.parameters_scroll.grab().save(str(ROOT/f'.venv/monitor-panel-{number+1}.png'))
                    editor.decoration_toggle.click();QTest.qWait(60)
                    editor.parameters_scroll.ensureWidgetVisible(editor.decoration_content);QTest.qWait(60)
                    editor.parameters_scroll.grab().save(str(ROOT/'.venv/monitor-panel-decoration.png'))
                    editor.parameters_scroll.ensureWidgetVisible(editor.subject_button);QTest.qWait(60)
                    editor.parameters_scroll.grab().save(str(ROOT/'.venv/monitor-panel-subject.png'))
                elif index==3:
                    import piccraft.collage.ascii_assets as ascii_assets
                    assert '背景拼贴' in editor.windowTitle()
                    names=ascii_assets.pattern_names()
                    assert len(names)==58
                    assert all(ascii_assets.tinted_pattern(name,'#dd3355') is not None for name in names)
                    deadline=time.monotonic()+30
                    while editor._np_full is None and time.monotonic()<deadline:QTest.qWait(50)
                    assert editor._np_full is not None,'本地分割模型未返回结果'
                    assert editor._np_full.shape==(480,640)
                    automatic_preview = editor.result_image.copy()
                    automatic_export = editor.image_for_export()
                    editor.begin_region()
                    editor.accept_rectangle(QRectF(0, 0, 320, 480))
                    editor.render_preview()
                    assert editor.result_image != automatic_preview
                    assert editor.image_for_export() != automatic_export
                    editor.auto_region_button.click()
                    editor.render_preview()
                    assert editor.result_image == automatic_preview
                    assert editor.image_for_export() == automatic_export
                    editor.pattern_picker.set_selection(names[:3]);editor.change_patterns()
                    editor.change_setting(region=(.25,.25,.5,.5))
                    editor.render_preview()
                else:
                    editor.mode_combo.setCurrentIndex(1)
                    editor.glitch_preview.selections=[(.1,.1,.7,.7)];editor.selection_changed()
                    saved_selection=list(editor.settings['rects']);seed=editor.settings['seed']
                    editor.strength_slider.setValue(35);editor.reset_preset_button.click()
                    assert editor.settings['strength']==.7
                    assert editor.settings['rects']==saved_selection and editor.settings['seed']==seed
                    assert editor.slider_labels['strength'][0].text()=='70%'
                for style in range(1 if index==2 else 2):
                    if index==4:
                        editor.style_combo.setCurrentIndex(style)
                        if style==1:
                            controls=editor.terminal_panel
                            controls.pool_combo.setCurrentIndex(controls.pool_combo.findData('custom'))
                            controls.custom_edit.setPlainText('HELLO WORLD\nOFFLINE VISUAL')
                            assert editor.terminal_settings['custom']=='HELLO WORLD\nOFFLINE VISUAL'
                    if index==3:
                        editor.style_combo.setCurrentIndex(style)
                        editor.render_preview()
                    reference = editor.image_for_export().convertToFormat(QImage.Format.Format_RGBA8888)
                    editor.comparison.split_button.click()
                    app.processEvents()
                    for suffix in ('png','jpg'):
                        path=Path(folder)/f'{index}-{style}.{suffix}'
                        with patch.object(QFileDialog,'getSaveFileName',return_value=(str(path),'')):
                            editor.export_image()
                        result=QImage(str(path))
                        assert result.size()==image.size() and result!=image
                        if suffix == 'png':
                            assert result.convertToFormat(QImage.Format.Format_RGBA8888) == reference, '分屏改变了导出像素'
                    editor.comparison.split_button.click()
                QTest.qWait(100)
                if index==4:
                    assert editor.terminal_panel.height()>=editor.terminal_panel.minimumSizeHint().height()
                editor.grab().save(str(ROOT/f'.venv/merged-mode-{index}.png'))
                editor.return_home();editor._back_dialog.done(QMessageBox.StandardButton.No)
                assert editor.isVisible()
                editor.return_home();editor._back_dialog.done(QMessageBox.StandardButton.Yes)
                assert editor not in home.editors
            assert home.source_image==image
        print('PASS: home routing; surveillance/background collage/glitch/terminal PNG+JPEG export; local segmentation; 58 assets; return confirmation; source preserved.')
    finally:
        home.close();app.processEvents()


if __name__=='__main__':main()
