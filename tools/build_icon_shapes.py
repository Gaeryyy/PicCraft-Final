"""将用户提供的平面图标描摹为矢量镂空资产，不修改源图片。"""

import json
import hashlib
import math
from pathlib import Path
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QImageReader


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "original icon design"
OUTPUT = ROOT / "assets" / "hollow_shapes" / "imported"

# 文件名、稳定标识、显示名、是否需要在文字特殊模式下保持可读。
ICONS = (
    ("'ω'.jpg", "omega-face", "微笑颜文字", True),
    ("( ╹ -╹)_.jpg", "puzzled-face", "疑惑颜文字", True),
    ("_333_.jpg", "triple-love", "爱意符号 333", True),
    ("_ω_.jpg", "happy-face", "开心颜文字", True),
    ("bs original tattoo.jpg", "swan", "天鹅", False),
    ("cupid.jpg", "cupid", "丘比特", False),
    ("curious.jpg", "curious", "好奇表情", True),
    ("earphones.jpg", "infinity-note", "无限音符", False),
    ("eat.jpg", "eat", "Eat 字样", True),
    ("eternal notes.jpg", "eternal-notes", "永恒音符", False),
    ("flower stamp.jpg", "flower-stamps", "双花邮票", False),
    ("heart note1.jpg", "heart-note-1", "爱心音符 1", False),
    ("heart note2.jpg", "heart-note-2", "爱心音符 2", False),
    ("heart note3.jpg", "heart-note-3", "爱心音符 3", False),
    ("holy.jpg", "holy", "Holy 字样", True),
    ("icon _3.jpg", "heart-outline", "手绘爱心", False),
    ("kawaii.jpg", "kawaii", "Kawaii 字样", True),
    ("kiss.jpg", "love-symbol", "爱心符号 <3", True),
    ("Kitty.jpg", "kitty", "像素小猫", False),
    ("love note.jpg", "love-notes", "Love 音符", True),
    ("mirror kiss.jpg", "kiss", "Kiss 字样", True),
    ("music note1.jpg", "bass-clef", "装饰低音谱号", False),
    ("note1.jpg", "treble-clef", "装饰高音谱号", False),
    ("oh！.jpg", "oh", "OH! 字样", True),
    ("paw.jpg", "paw", "猫爪", False),
    ("rabbit.jpg", "rabbit", "点阵兔子", False),
    ("rain drop.jpg", "drop-outline", "空心水滴", False),
    ("smile.jpg", "smile", "Smile 字样", True),
    ("star of notes.jpg", "star-notes", "音符星星", False),
    ("tried.jpg", "tired", "Tired 字样", True),
    ("twin heart.jpg", "twin-hearts", "双爱心", False),
    ("ugh.jpg", "ugh", "UGH 字样", True),
    ("whirlpool.jpg", "swirl", "旋涡", False),
    ("wh？.jpg", "who", "WHO? 字样", True),
    ("wing.jpg", "wing", "小翅膀", False),
    ("Wtff.jpg", "surprised-face", "惊讶颜文字", True),
    ("爱.jpg", "love-character", "繁体爱字", True),
)


def foreground_mask(image, crop_footer=False, component_ratio=.0001):
    image = image.convertToFormat(image.Format.Format_RGB888)
    width, height = image.width(), image.height()
    raw = bytes(image.constBits())
    stride = image.bytesPerLine()
    def rgb(x, y):
        pos = y * stride + x * 3
        return raw[pos:pos+3]
    border = [rgb(x, y) for y in (0, height-1) for x in range(width)]
    border += [rgb(x, y) for x in (0, width-1) for y in range(height)]
    background = [sorted(pixel[c] for pixel in border)[len(border)//2] for c in range(3)]
    differences = []
    for y in range(height):
        for x in range(width):
            pixel = rgb(x, y)
            differences.append(max(abs(pixel[c]-background[c]) for c in range(3)))
    peak = sorted(differences)[int(len(differences)*.995)]
    threshold = max(10, min(40, peak * .25))
    mask = [bytearray(width) for _ in range(height)]
    for y in range(height):
        for x in range(width):
            if differences[y*width+x] >= threshold and (not crop_footer or y < height*.82):
                mask[y][x] = 1
    # 删除 JPEG 背景碎点，保留颜文字的点与兔子的点阵结构。
    seen = [bytearray(width) for _ in range(height)]
    components = []
    for y in range(height):
        for x in range(width):
            if not mask[y][x] or seen[y][x]:
                continue
            stack = [(x, y)]
            seen[y][x] = 1
            pixels = []
            while stack:
                px, py = stack.pop()
                pixels.append((px, py))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        nx, ny = px+dx, py+dy
                        if 0 <= nx < width and 0 <= ny < height and mask[ny][nx] and not seen[ny][nx]:
                            seen[ny][nx] = 1
                            stack.append((nx, ny))
            components.append(pixels)
    if not components:
        raise ValueError("未识别到图案主体")
    minimum = max(2, max(map(len, components)) * component_ratio)
    for component in components:
        xs = [p[0] for p in component]
        ys = [p[1] for p in component]
        border_line = ((min(ys) <= 1 or max(ys) >= height-2) and max(xs)-min(xs) > width*.8 and max(ys)-min(ys) < height*.02)
        border_line |= ((min(xs) <= 1 or max(xs) >= width-2) and max(ys)-min(ys) > height*.8 and max(xs)-min(xs) < width*.02)
        if len(component) < minimum or border_line:
            for x, y in component:
                mask[y][x] = 0
    return mask, threshold


def trace_boundaries(mask):
    height, width = len(mask), len(mask[0])
    edges = {}
    def edge(start, end):
        edges.setdefault(start, set()).add(end)
    for y, row in enumerate(mask):
        for x, value in enumerate(row):
            if not value:
                continue
            if y == 0 or not mask[y-1][x]: edge((x,y), (x+1,y))
            if x == width-1 or not mask[y][x+1]: edge((x+1,y), (x+1,y+1))
            if y == height-1 or not mask[y+1][x]: edge((x+1,y+1), (x,y+1))
            if x == 0 or not mask[y][x-1]: edge((x,y+1), (x,y))
    directions = {(1,0): 0, (0,1): 1, (-1,0): 2, (0,-1): 3}
    while edges:
        start = next(iter(edges))
        current = start
        incoming = 0
        points = [start]
        while True:
            options = edges[current]
            def priority(end):
                direction = directions[(end[0]-current[0], end[1]-current[1])]
                turn = (direction-incoming) % 4
                return {1:0, 0:1, 3:2, 2:3}[turn]
            end = min(options, key=priority)
            incoming = directions[(end[0]-current[0], end[1]-current[1])]
            options.remove(end)
            if not options: del edges[current]
            current = end
            if current == start:
                break
            points.append(current)
        # 先删除直线中间点；保留内环，由 evenodd 填充实现图案内部镂空。
        corners = []
        for i, point in enumerate(points):
            previous, following = points[i-1], points[(i+1) % len(points)]
            if (point[0]-previous[0])*(following[1]-point[1]) != (point[1]-previous[1])*(following[0]-point[0]):
                corners.append(point)
        if len(corners) >= 3:
            yield corners


def simplify(points, tolerance=.45):
    """小点原样保留，长轮廓做有限误差的折线简化。"""
    if len(points) < 12:
        return points
    def rdp(line):
        if len(line) < 3: return line
        a, b = line[0], line[-1]
        dx, dy = b[0]-a[0], b[1]-a[1]
        denom = max(math.hypot(dx,dy), 1e-9)
        distances = [abs(dy*(p[0]-a[0])-dx*(p[1]-a[1]))/denom for p in line[1:-1]]
        index = max(range(len(distances)), key=distances.__getitem__)
        if distances[index] <= tolerance: return [a,b]
        index += 1
        return rdp(line[:index+1])[:-1] + rdp(line[index:])
    split = len(points)//2
    return rdp(points[:split+1])[:-1] + rdp(points[split:]+points[:1])[:-1]


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    catalog = []
    for filename, key, label, readable in ICONS:
        reader = QImageReader(str(SOURCE / filename))
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull(): raise ValueError(f"无法读取：{filename}")
        if max(image.width(),image.height()) > 800:
            image = image.scaled(800,800,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
        component_ratio = .002 if key == "paw" else .0005 if key == "wing" else .0001
        mask, threshold = foreground_mask(image, filename == "earphones.jpg", component_ratio)
        contours = [simplify(points) for points in trace_boundaries(mask)]
        xs = [p[0] for points in contours for p in points]
        ys = [p[1] for points in contours for p in points]
        left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
        height = bottom-top
        normalized = [[[round((x-left)/height,6),round((y-top)/height,6)] for x,y in points] for points in contours]
        data = {"width": (right-left)/height, "contours": normalized}
        (OUTPUT/f"{key}.json").write_text(json.dumps(data,separators=(',',':')),encoding="utf-8")
        svg_paths = []
        for points in normalized:
            svg_paths.append("M"+" L".join(f"{x} {y}" for x,y in points)+" Z")
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {data["width"]} 1"><path fill="black" fill-rule="evenodd" d="{" ".join(svg_paths)}"/></svg>'
        (OUTPUT/f"{key}.svg").write_text(svg,encoding="utf-8")
        catalog.append({"id":key,"label":label,"readable":readable,"source":filename,
                        "file":f"{key}.json","threshold":threshold,"contours":len(contours),
                        "source_sha256":hashlib.sha256((SOURCE/filename).read_bytes()).hexdigest()})
        print(f"{key}: {len(contours)} contours",flush=True)
    (OUTPUT/"catalog.json").write_text(json.dumps(catalog,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Built {len(catalog)} vector shapes.")


if __name__ == "__main__":
    sys.setrecursionlimit(10000)
    main()
