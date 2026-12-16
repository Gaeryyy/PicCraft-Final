"""真实桌面 WebGL 验证：离线资源、所有网点样式、原图导出与返回流程。"""
import sys
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from piccraft.app import HomeWindow,STYLE
from PySide6.QtCore import QEvent,QCoreApplication,Qt
from PySide6.QtCore import QUrl
from PySide6.QtGui import QImage,QPainter,QColor,QLinearGradient
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox,QColorDialog
from PySide6.QtTest import QTest
from piccraft.halftone.halftone_renderer import LocalOnly
from build_paper_dots import build


def wait_until(condition,editor):
    end=time.monotonic()+40
    while not condition() and time.monotonic()<end:
        if editor.renderer.error:raise AssertionError(editor.renderer.error)
        QTest.qWait(30)
    assert condition(),editor.note.text()


def main():
    assert build()==(ROOT/'assets/halftone/paper-dots.bundle.js').read_text(encoding='utf-8')
    app=QApplication([]);app.setStyle('Fusion');app.setStyleSheet(STYLE)
    class Request:
        def __init__(self,url):self.url=url;self.blocked=False
        def requestUrl(self):return QUrl(self.url)
        def block(self,value):self.blocked=value
    interceptor=LocalOnly()
    remote=Request('https://example.invalid/test');interceptor.interceptRequest(remote)
    local=Request(QUrl.fromLocalFile(str(ROOT/'assets/halftone/index.html')).toString());interceptor.interceptRequest(local)
    assert remote.blocked and not local.blocked
    image=QImage(1600,1000,QImage.Format.Format_RGB32)
    painter=QPainter(image)
    gradient=QLinearGradient(0,0,1600,1000)
    gradient.setColorAt(0,QColor('#d04050'));gradient.setColorAt(1,QColor('#2030bb'))
    painter.fillRect(image.rect(),gradient);painter.end()
    snapshot=image.copy()
    home=HomeWindow();home.source_image=image;home.image_path=Path('sample.png');home.show();home.select_mode(1)
    editor=next(iter(home.editors))
    try:
        wait_until(lambda:editor.preview_revision==editor.revision,editor)
        assert editor.renderer.initialized and editor.export_button.isEnabled()
        assert editor.result_image.size()==editor.preview_source.size()
        editor.close()
        assert editor._back_dialog is not None
        editor._back_dialog.button(QMessageBox.StandardButton.No).click()
        assert editor.isVisible() and not editor.renderer.closed
        editor.schedule_preview()
        wait_until(lambda:editor.preview_revision==editor.revision,editor)
        initial_uniforms={key:panel.uniforms() for key,panel in editor.panels.items()}
        initial_dots=editor.result_image.copy()
        for key in editor.panels:
            editor.filter_combo.setCurrentIndex(editor.filter_combo.findData(key))
            wait_until(lambda:editor.preview_revision==editor.revision,editor)
            controls=editor.panels[key]
            assert controls.colors!=dict((uniform,value) for uniform,_,value in controls.config['colors'])
            before=editor.uniforms()
            before_colors=dict(controls.colors)
            other_colors={name:dict(panel.colors) for name,panel in editor.panels.items() if name!=key}
            editor.mood_button.click()
            wait_until(lambda:editor.preview_revision==editor.revision,editor)
            after=editor.uniforms()
            if key=='cmyk':
                assert editor.mood_button.text()=='随机色调'
                assert before_colors==controls.colors
                assert any(before[f'u_color{channel}'][3]!=after[f'u_color{channel}'][3] for channel in 'CMYK')
                assert all(before[f'u_color{channel}'][:3]==after[f'u_color{channel}'][:3] for channel in 'CMYK')
                assert {k:v for k,v in before.items() if k not in controls.config['fixed_colors']}=={k:v for k,v in after.items() if k not in controls.config['fixed_colors']}
            else:
                assert before_colors!=controls.colors
                assert {k:v for k,v in before.items() if k not in controls.colors}=={k:v for k,v in after.items() if k not in controls.colors}
            assert all(editor.panels[name].colors==colors for name,colors in other_colors.items())
        editor.filter_combo.setCurrentIndex(0)
        wait_until(lambda:editor.preview_revision==editor.revision,editor)
        outputs=[]
        for style in range(4):
            editor.type_combo.setCurrentIndex(style)
            editor.sliders['u_contrast'].setValue(60)
            editor.sliders['u_size'].setValue(55)
            editor.grid_combo.setCurrentIndex(style%2)
            wait_until(lambda:editor.preview_revision==editor.revision,editor)
            outputs.append(editor.result_image.copy())
        assert any(output!=outputs[0] for output in outputs[1:])
        editor.original_check.setChecked(True)
        wait_until(lambda:editor.preview_revision==editor.revision,editor)
        assert not editor.front_button.isEnabled()
        dots=editor.panels['dots']
        assert dots.color_mode_combo.currentData() is True
        assert dots.color_rows['u_colorFront'].isHidden()
        front,back=dots.colors['u_colorFront'],dots.colors['u_colorBack']
        assert editor.mood_button.text()=='随机背景色'
        editor.mood_button.click()
        wait_until(lambda:editor.preview_revision==editor.revision,editor)
        assert dots.colors['u_colorFront']==front and dots.colors['u_colorBack']!=back
        assert snapshot==image
        editor.comparison.split_button.click()
        editor.preview.zoom_by(1.25)
        position = editor.preview.image_rect()
        comparison = editor.preview.grab().toImage()
        QTest.keyPress(editor.preview, Qt.Key.Key_Space)
        assert editor.preview.grab().toImage() != comparison
        QTest.keyRelease(editor.preview, Qt.Key.Key_Space)
        assert editor.preview.grab().toImage() == comparison
        assert editor.preview.image_rect() == position
        # 保持分屏，检查导出仍然为完整的高清滤镜图。
        with tempfile.TemporaryDirectory() as folder:
            for suffix in ('png','jpg'):
                path=str(Path(folder)/f'halftone.{suffix}')
                with patch.object(QFileDialog,'getSaveFileName',return_value=(path,'')):
                    editor.export_image()
                wait_until(lambda:not editor.exporting,editor)
                exported=QImage(path)
                assert exported.size()==image.size() and exported!=image
                if suffix=='png':
                    small=exported.scaled(editor.result_image.size(),Qt.AspectRatioMode.IgnoreAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGB32)
                    preview=editor.result_image.convertToFormat(QImage.Format.Format_RGB32)
                    a,b=bytes(small.constBits()),bytes(preview.constBits())
                    difference=sum(abs(a[i]-b[i]) for i in range(0,len(a),17))/(len(a)//17+1)
                    assert difference<30,f'Preview/export drift: {difference}'
                    print(f'Preview/export mean sampled difference: {difference:.2f}/255',flush=True)
        editor.comparison.split_button.click()
        editor.preview.fit_view()
        for shader in ('glass','cmyk'):
            editor.filter_combo.setCurrentIndex(editor.filter_combo.findData(shader))
            wait_until(lambda:editor.preview_revision==editor.revision,editor)
            panel=editor.panels[shader]
            initial=editor.result_image.copy()
            assert not initial.isNull() and initial!=editor.preview_source
            if shader=='glass':
                for key in ('u_shape','u_distortionShape'):
                    combo=panel.combos[key]
                    for index in range(combo.count()):
                        combo.setCurrentIndex(index)
                        wait_until(lambda:editor.preview_revision==editor.revision,editor)
                panel.combos['u_shape'].setCurrentIndex(0)
                panel.combos['u_distortionShape'].setCurrentIndex(1)
                panel.sliders['u_angle'].setValue(45)
                panel.sliders['u_blur'].setValue(15)
                panel.sliders['u_distortion'].setValue(75)
            else:
                assert set(panel.color_buttons)=={'u_colorBack'}
                assert not any(key.startswith(('u_flood','u_gain')) for key in panel.sliders)
                fixed={key:value[:3] for key,value in panel.uniforms().items() if key in panel.config['fixed_colors']}
                for concentration in (0,100,200):
                    for channel in 'CMYK':panel.sliders[f'ink_{channel}'].setValue(concentration)
                    uniforms=panel.uniforms()
                    assert all(uniforms[f'u_color{channel}'][3]==concentration/100 for channel in 'CMYK')
                    assert all(uniforms[key][:3]==value for key,value in fixed.items())
                for channel in 'CMYK':panel.sliders[f'ink_{channel}'].setValue(0)
                wait_until(lambda:editor.preview_revision==editor.revision,editor)
                paper=QColor(panel.colors['u_colorBack'])
                for x,y in ((10,10),(300,200),(800,500)):
                    pixel=editor.result_image.pixelColor(x,y)
                    assert max(abs(a-b) for a,b in zip(pixel.getRgb(),paper.getRgb()))<=2
                panel.sliders['ink_C'].setValue(200)
                wait_until(lambda:editor.preview_revision==editor.revision,editor)
                cyan_image=editor.result_image.copy()
                panel.sliders['ink_C'].setValue(50)
                wait_until(lambda:editor.preview_revision==editor.revision,editor)
                assert cyan_image!=editor.result_image
                for channel in 'CMYK':panel.sliders[f'ink_{channel}'].setValue(100)
                for index in range(panel.combos['u_type'].count()):
                    panel.combos['u_type'].setCurrentIndex(index)
                    wait_until(lambda:editor.preview_revision==editor.revision,editor)
                panel.sliders['u_gridNoise'].setValue(60)
                panel.sliders['ink_C'].setValue(125)
                panel.sliders['ink_M'].setValue(70)
                panel.sliders['u_grainOverlay'].setValue(10)
            wait_until(lambda:editor.preview_revision==editor.revision,editor)
            assert initial!=editor.result_image
            saved=editor.uniforms()
            saved_image=editor.result_image.copy()
            editor.filter_combo.setCurrentIndex(0)
            wait_until(lambda:editor.preview_revision==editor.revision,editor)
            editor.filter_combo.setCurrentIndex(editor.filter_combo.findData(shader))
            wait_until(lambda:editor.preview_revision==editor.revision,editor)
            assert editor.uniforms()==saved and editor.result_image==saved_image
            with tempfile.TemporaryDirectory() as folder:
                for suffix in ('png','jpg'):
                    path=str(Path(folder)/f'{shader}.{suffix}')
                    with patch.object(QFileDialog,'getSaveFileName',return_value=(path,'')):
                        editor.export_image()
                    wait_until(lambda:not editor.exporting,editor)
                    exported=QImage(path)
                    assert exported.size()==image.size() and exported!=image
                    if suffix=='png':
                        small=exported.scaled(editor.result_image.size(),Qt.AspectRatioMode.IgnoreAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGB32)
                        preview=editor.result_image.convertToFormat(QImage.Format.Format_RGB32)
                        a,b=bytes(small.constBits()),bytes(preview.constBits())
                        difference=sum(abs(a[i]-b[i]) for i in range(0,len(a),17))/(len(a)//17+1)
                        assert difference<30,f'{shader} preview/export drift: {difference}'
                        print(f'{shader} preview/export mean difference: {difference:.2f}/255',flush=True)
            editor.preview.fit_view()
            editor.grab().save(str(ROOT/f'.venv/{shader}-ui.png'))
            editor.result_image.save(str(ROOT/f'.venv/{shader}-preview.png'))
        glass=editor.panels['glass']
        with patch.object(QColorDialog,'getColor',return_value=QColor('#80ff0000')):
            glass.choose_color('u_colorBack','Background')
        assert .49<glass.uniforms()['u_colorBack'][3]<.51
        assert set(editor.panels)=={'dots','glass','cmyk'} and editor.filter_combo.count()==3
        editor.preview.zoom_by(1.5)
        editor.grab().save(str(ROOT/'.venv/halftone-ui.png'))
        editor.result_image.save(str(ROOT/'.venv/halftone-preview.png'))
        states={key:panel.uniforms() for key,panel in editor.panels.items()}
        for key,panel in editor.panels.items():
            editor.filter_combo.setCurrentIndex(editor.filter_combo.findData(key))
            editor.reset_button.click()
            wait_until(lambda:editor.preview_revision==editor.revision,editor)
            assert panel.uniforms()==initial_uniforms[key]
            assert all(other.uniforms()==states[name] for name,other in editor.panels.items() if name!=key)
            states[key]=panel.uniforms()
            if key=='dots':assert editor.result_image==initial_dots
            editor.parameters_scroll.verticalScrollBar().setValue(0);QTest.qWait(50)
            editor.parameters_scroll.grab().save(str(ROOT/f'.venv/{key}-basic-ui.png'))
            editor.parameters_scroll.ensureWidgetVisible(panel.palette_group);QTest.qWait(50)
            editor.parameters_scroll.grab().save(str(ROOT/f'.venv/{key}-palette-ui.png'))
            panel.advanced_toggle.click()
            QTest.qWait(80)
            assert panel.advanced_content.height()>=panel.advanced_content.minimumSizeHint().height()
            advanced_row=next(row for name,row in panel.control_rows.items()
                              if name not in panel.config['basic'] and not name.startswith('ink_'))
            editor.parameters_scroll.ensureWidgetVisible(advanced_row);QTest.qWait(50)
            editor.parameters_scroll.grab().save(str(ROOT/f'.venv/{key}-advanced-ui.png'))
        editor.return_home();editor._back_dialog.done(QMessageBox.StandardButton.No)
        assert editor.isVisible()
        editor.return_home();editor._back_dialog.done(QMessageBox.StandardButton.Yes)
        assert not home.editors and home.isVisible()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        print('PASS: three filters; grouped panels; original-mode background randomization; independent reset; whole mood palettes; all subtypes; alpha colors; original-size PNG/JPEG; return confirmation.',flush=True)
    finally:
        home.close();app.processEvents()


if __name__=='__main__':main()
