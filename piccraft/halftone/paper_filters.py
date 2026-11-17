"""固定版本 Paper Shaders 的三种滤镜参数，滑块数值按各自单位换算。"""

# 滑块：(uniform, 中文名, 最小值, 最大值, 默认值, 换算除数)
FILTERS={
    'dots':{
        'name':'半调网点 · Halftone Dots',
        'basic':('u_type','u_grid','u_size','u_radius','u_contrast','u_inverted'),
        'basic_hint':'点阵尺度调整整体大小与间距；网点粗细调整单个点的饱满程度。',
        'tips':{'u_size':'调整整套点阵的大小与间距，数值越大，点阵越大、越稀。',
                'u_radius':'在相同点阵尺度下，调整单个网点的饱满程度。'},
        'combos':[
            ('u_type','网点样式',[('经典网点',0),('融合网点',1),('空心网点',2),('柔和网点',3)],0),
            ('u_grid','排列方式',[('方形网格',0),('六角网格',1)],0)],
        'sliders':[
            ('u_size','点阵尺度',0,100,35,100),('u_radius','网点粗细',0,200,125,100),
            ('u_contrast','对比度',0,100,40,100),('u_grainMixer','网点破损感',0,100,0,100),
            ('u_grainOverlay','画面颗粒',0,100,0,100),('u_grainSize','颗粒大小',0,100,50,100)],
        'checks':[('u_originalColors','保留照片原色'),('u_inverted','反转明暗')],
        'colors':[('u_colorFront','网点颜色','#2b2b2b'),('u_colorBack','背景颜色','#f2f1e8')],
    },
    'glass':{
        'name':'条纹玻璃 · Fluted Glass',
        'basic':('u_shape','u_size','u_angle','u_distortion','u_blur'),
        'combos':[
            ('u_shape','条纹形状',[('直条纹',1),('不规则条纹',2),('波浪',3),('锯齿',4),('图案网格',5)],1),
            ('u_distortionShape','折射形态',[('棱镜',1),('透镜',2),('轮廓',3),('层叠',4),('平面',5)],1)],
        'sliders':[
            ('u_size','条纹大小',0,100,50,100),('u_angle','条纹角度',0,180,0,1),
            ('u_distortion','折射强度',0,100,50,100),('u_shift','图像偏移',-100,100,0,100),
            ('u_stretch','条纹拉伸',0,100,0,100),('u_blur','模糊程度',0,100,0,100),
            ('u_shadows','阴影强度',0,100,25,100),('u_highlights','高光强度',0,100,10,100),
            ('u_edges','边缘柔化',0,100,25,100),
            ('u_marginLeft','左侧留边',0,100,0,100),('u_marginRight','右侧留边',0,100,0,100),
            ('u_marginTop','顶部留边',0,100,0,100),('u_marginBottom','底部留边',0,100,0,100),
            ('u_grainMixer','边缘颗粒',0,100,0,100),('u_grainOverlay','画面颗粒',0,100,0,100)],
        'colors':[('u_colorBack','背景色','#00000000'),('u_colorShadow','阴影色','#000000'),
                  ('u_colorHighlight','高光色','#ffffff')],
    },
    'cmyk':{
        'name':'CMYK 半调印刷 · Halftone CMYK',
        'basic':('u_type','u_size','u_contrast'),
        'combos':[('u_type','印刷样式',[('网点',0),('油墨',1),('锐利',2)],1)],
        'sliders':[
            ('u_size','网点大小',0,100,20,100),('u_contrast','对比度',0,200,100,100),
            ('u_softness','边缘柔和度',0,100,100,100),('u_gridNoise','网点位置扰动',0,100,20,100),
            ('u_grainMixer','边缘颗粒',0,100,0,100),('u_grainOverlay','画面颗粒',0,100,0,100),
            ('u_grainSize','颗粒大小',0,100,50,100),
            *[(f'ink_{channel}',f'{name}浓度',0,200,100,100)
              for channel,name in zip('CMYK',('青色','品红','黄色','黑色'))]],
        'colors':[('u_colorBack','纸张颜色','#fbfaf5')],
        'fixed_colors':{'u_colorC':'#00ffff','u_colorM':'#ff00ff','u_colorY':'#ffff00','u_colorK':'#000000'},
        'hint':'四色油墨固定。浓度 0% 表示不用该色，100% 为正常，200% 为加浓；可用四色浓度调整整体色调。',
    },
}
