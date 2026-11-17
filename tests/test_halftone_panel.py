"""三种半调面板的配色方式、颗粒依赖和恢复行为回归。"""
import unittest
from PySide6.QtWidgets import QApplication
from piccraft.halftone.halftone_editor import FilterPanel
from piccraft.halftone.paper_filters import FILTERS

APP=QApplication.instance() or QApplication([])


class HalftonePanelTests(unittest.TestCase):
    def test_original_color_mode_hides_only_ink_color(self):
        panel=FilterPanel(FILTERS['dots'])
        try:
            panel.color_mode_combo.setCurrentIndex(1)
            self.assertTrue(panel.uniforms()['u_originalColors'])
            self.assertTrue(panel.color_rows['u_colorFront'].isHidden())
            self.assertFalse(panel.color_rows['u_colorBack'].isHidden())
            self.assertEqual(panel.mood_button.text(),'随机背景色')
            panel.checks['u_originalColors'].setChecked(False)
            self.assertEqual(panel.color_mode_combo.currentData(),False)
            self.assertFalse(panel.color_rows['u_colorFront'].isHidden())
            self.assertEqual(panel.mood_button.text(),'氛围随机选色')
        finally:panel.close()

    def test_grain_size_depends_on_either_grain_strength(self):
        for key in ('dots','cmyk'):
            panel=FilterPanel(FILTERS[key])
            try:
                size=panel.sliders['u_grainSize']
                self.assertFalse(size.isEnabled())
                panel.sliders['u_grainMixer'].setValue(20)
                self.assertTrue(size.isEnabled())
                panel.sliders['u_grainMixer'].setValue(0)
                panel.sliders['u_grainOverlay'].setValue(30)
                self.assertTrue(size.isEnabled())
                panel.sliders['u_grainOverlay'].setValue(0)
                self.assertFalse(size.isEnabled())
            finally:panel.close()

    def test_reset_recovers_initial_palette_and_defaults_once(self):
        for key,config in FILTERS.items():
            panel=FilterPanel(config)
            try:
                colors={name:'#99aabb' for name in panel.colors}
                panel.apply_colors(colors,notify=False);panel.initial_colors=dict(colors)
                initial=panel.uniforms()
                for slider in panel.sliders.values():slider.setValue(slider.maximum())
                for combo in panel.combos.values():combo.setCurrentIndex(combo.count()-1)
                for check in panel.checks.values():check.setChecked(True)
                panel.apply_colors({name:'#112233' for name in panel.colors})
                changes=[];panel.changed.connect(lambda:changes.append(True))
                panel.reset_defaults()
                self.assertEqual(panel.uniforms(),initial)
                self.assertEqual(changes,[True])
            finally:panel.close()

    def test_advanced_toggle_keeps_render_parameters(self):
        for config in FILTERS.values():
            panel=FilterPanel(config)
            try:
                before=panel.uniforms();changes=[]
                panel.changed.connect(lambda:changes.append(True))
                self.assertTrue(panel.advanced_content.isHidden())
                panel.advanced_toggle.click()
                self.assertFalse(panel.advanced_content.isHidden())
                panel.advanced_toggle.click()
                self.assertTrue(panel.advanced_content.isHidden())
                self.assertEqual(panel.uniforms(),before)
                self.assertFalse(changes)
            finally:panel.close()


if __name__=='__main__':unittest.main()
