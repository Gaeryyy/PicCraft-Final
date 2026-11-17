"""三种滤镜的照片相关配色、完整角色与明暗关系检查。"""
from random import Random
import unittest
from PySide6.QtGui import QImage,QColor
from piccraft.common.palette import image_palette,recommend_filter_palette,color_contrast,random_ink_concentrations
from piccraft.halftone.paper_filters import FILTERS


class FilterPaletteTests(unittest.TestCase):
    def test_random_ink_concentrations_vary_color_balance(self):
        previous={f'ink_{channel}':100 for channel in 'CMYK'}
        rng=Random(42)
        for _ in range(100):
            values=random_ink_concentrations(previous,rng)
            self.assertEqual(set(values),set(previous))
            self.assertTrue(all(0<=value<=200 for value in values.values()))
            self.assertGreaterEqual(max(abs(values[key]-previous[key]) for key in values),25)
            self.assertGreater(max(values[f'ink_{c}'] for c in 'CMY')-min(values[f'ink_{c}'] for c in 'CMY'),40)
            previous=values

    def test_complete_palettes_change_and_have_contrast(self):
        for key,config in FILTERS.items():
            expected={item[0] for item in config['colors']} | set(config.get('fixed_colors',{}))
            previous=None
            rng=Random(42)
            for _ in range(20):
                colors=recommend_filter_palette([(45,110,190),(60,150,170)],key,previous,rng)
                self.assertEqual(set(colors),expected)
                self.assertNotEqual(colors,previous)
                self.assertTrue(all(QColor(value).isValid() for value in colors.values()))
                if key=='dots':self.assertGreaterEqual(color_contrast(colors['u_colorFront'],colors['u_colorBack']),4.5)
                if key=='glass':
                    self.assertGreater(QColor(colors['u_colorHighlight']).lightnessF(),QColor(colors['u_colorBack']).lightnessF())
                    self.assertGreater(QColor(colors['u_colorBack']).lightnessF(),QColor(colors['u_colorShadow']).lightnessF())
                previous=colors

    def test_photo_colors_affect_every_filter(self):
        red=QImage(40,40,QImage.Format.Format_RGB32);red.fill(QColor('#bb3333'))
        blue=QImage(40,40,QImage.Format.Format_RGB32);blue.fill(QColor('#3344cc'))
        for key in FILTERS:
            first=recommend_filter_palette(image_palette(red),key,rng=Random(12))
            second=recommend_filter_palette(image_palette(blue),key,rng=Random(12))
            self.assertNotEqual(first,second)

    def test_grayscale_stays_neutral_in_dot_palette(self):
        colors=recommend_filter_palette([(128,128,128)],'dots',rng=Random(8))
        for value in colors.values():
            color=QColor(value)
            self.assertEqual(color.red(),color.green());self.assertEqual(color.green(),color.blue())

    def test_cmyk_roles_are_distinct_and_paper_is_light(self):
        for seed in range(20):
            colors=recommend_filter_palette([(180,80,130)],'cmyk',rng=Random(seed))
            self.assertTrue(.43<QColor(colors['u_colorC']).hueF()<.62)
            self.assertTrue(.80<QColor(colors['u_colorM']).hueF()<.99)
            self.assertTrue(.10<QColor(colors['u_colorY']).hueF()<.20)
            self.assertGreater(color_contrast(colors['u_colorBack'],colors['u_colorK']),7)


if __name__=='__main__':unittest.main()
