"""离线主色聚类与相近色推荐。无第三方数值计算依赖。"""

from collections import Counter
import colorsys
import random

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor


def image_palette(image):
    """缩小采样、量化，再以加权 K-means 提取最多 5 个主色。"""
    sample = image.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
    histogram = Counter()
    for y in range(sample.height()):
        for x in range(sample.width()):
            color = sample.pixelColor(x, y)
            if color.alpha() > 128:
                histogram[(color.red() // 16 * 16 + 8,
                           color.green() // 16 * 16 + 8,
                           color.blue() // 16 * 16 + 8)] += 1
    if not histogram:
        return [(128, 128, 128)]
    ordered = histogram.most_common()
    centers = [ordered[0][0]]
    # 按频率及与已有颜色的距离选初始簇，避免主色全落在相同色域。
    for _ in range(min(5, len(ordered)) - 1):
        candidate = max(histogram, key=lambda rgb: min(sum((a-b)**2 for a, b in zip(rgb, center))
                                                       for center in centers) * histogram[rgb] ** .5)
        if candidate in centers:
            break
        centers.append(candidate)
    weights = []
    for _ in range(8):
        sums = [[0., 0., 0., 0] for _ in centers]
        for rgb, weight in ordered:
            index = min(range(len(centers)), key=lambda i: sum((a-b)**2 for a, b in zip(rgb, centers[i])))
            for channel in range(3):
                sums[index][channel] += rgb[channel] * weight
            sums[index][3] += weight
        weights = [item[3] for item in sums]
        centers = [tuple(item[c] / item[3] for c in range(3)) if item[3] else centers[i]
                   for i, item in enumerate(sums)]
    return [tuple(round(c) for c in center) for center, weight in
            sorted(zip(centers, weights), key=lambda item: item[1], reverse=True) if weight]


def harmonious_colors(image):
    """按图片主色生成同色系与邻近色，保留灰度照片的中性色调。"""
    palette = image_palette(image)
    candidates = []
    for r, g, b in palette:
        hue, light, saturation = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        for offset in (0, -.035, .035):
            for level in (.28, .46, .72):
                if saturation < .08:
                    offset = 0
                    sat = 0
                else:
                    sat = min(.58, max(.12, saturation * .70))
                rgb = colorsys.hls_to_rgb((hue + offset) % 1, level, sat)
                color = QColor.fromRgbF(*rgb).name()
                if color not in candidates:
                    candidates.append(color)
    return candidates


def choose_recommended_color(candidates, previous=None, rng=None):
    rng = rng or random.SystemRandom()
    available = [color for color in candidates if color != previous]
    return rng.choice(available or candidates)


def color_contrast(first,second):
    def luminance(value):
        c=QColor(value)
        channels=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4
                  for v in (c.redF(),c.greenF(),c.blueF())]
        return sum(a*b for a,b in zip(channels,(.2126,.7152,.0722)))
    a,b=sorted((luminance(first),luminance(second)))
    return (b+.05)/(a+.05)


def random_ink_concentrations(previous=None,rng=None):
    """以不同四色配比产生暖、冷、红、绿、紫等偏色，避免仅整体变暗。"""
    rng=rng or random.SystemRandom()
    profiles=((65,115,155),(155,100,65),(65,155,115),
              (145,65,135),(130,150,60),(60,130,150))
    for _ in range(12):
        base=rng.choice(profiles)
        result={f'ink_{channel}':value+rng.randint(-12,12) for channel,value in zip('CMY',base)}
        result['ink_K']=rng.randint(65,110)
        if previous is None or max(abs(result[key]-previous[key]) for key in result)>=25:
            return result
    # 固定随机源连续抽到同一套时，反转彩色油墨配比以确保刷新。
    return {**{f'ink_{channel}':200-previous[f'ink_{channel}'] for channel in 'CMY'},
            'ink_K':result['ink_K']}


def recommend_filter_palette(dominant_colors,filter_key,previous=None,rng=None):
    """从照片主色派生角色配色；随机只改变氛围，不改变布局或滤镜参数。"""
    rng=rng or random.SystemRandom()
    if filter_key not in ('dots','glass','cmyk'):
        raise ValueError('未知的滤镜类型')
    dominant_colors=dominant_colors or [(128,128,128)]
    for _ in range(12):
        pool=dominant_colors[:3]
        red,green,blue=rng.choices(pool,weights=(.65,.25,.10)[:len(pool)],k=1)[0]
        hue,_,saturation=colorsys.rgb_to_hls(red/255,green/255,blue/255)
        neutral=saturation<.08
        hue=(hue+rng.uniform(-.035,.035))%1
        chroma=0 if neutral else min(.62,max(.15,saturation*.75))
        def color(h,l,s):
            return QColor.fromRgbF(*colorsys.hls_to_rgb(h%1,l,max(0,min(1,s)))).name()
        if filter_key=='dots':
            light=rng.random()<.72
            back=color(hue,rng.uniform(.88,.96) if light else rng.uniform(.09,.18),chroma*.50)
            front=color(hue+rng.uniform(-.06,.06),rng.uniform(.10,.25) if light else rng.uniform(.80,.94),chroma)
            if color_contrast(front,back)<4.5:
                front=color(hue,.06 if light else .97,chroma*.65)
            result={'u_colorFront':front,'u_colorBack':back}
        elif filter_key=='glass':
            result={
                'u_colorBack':color(hue,rng.uniform(.74,.91),chroma*.55),
                'u_colorShadow':color(hue+rng.uniform(-.045,.045),rng.uniform(.08,.21),chroma),
                'u_colorHighlight':color(hue+rng.uniform(-.045,.045),rng.uniform(.91,.98),chroma*.40),
            }
        else:
            # CMYK 油墨使用固定屏幕参考色，推荐只改变纸张背景。
            result={
                'u_colorBack':color(hue,rng.uniform(.92,.97),chroma*.55),
                'u_colorC':'#00ffff','u_colorM':'#ff00ff','u_colorY':'#ffff00','u_colorK':'#000000',
            }
        if result!=previous:return result
    # 即使传入固定随机源，也避免连续返回完全相同的一套。
    value=QColor(result['u_colorBack'])
    value.setRed((value.red()+1)%256)
    result['u_colorBack']=value.name()
    return result
