"""终端美学：代码排版、双色调滤镜与故障叠加（numpy + QPainter）。"""

import math
import random

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter

from piccraft.glitch.glitch import array_to_qimage, qimage_to_array

LAYOUTS = {
    "bands": "水平条带",
    "scatter": "自由散布",
    "block": "居中段落",
    "projected": "贴脸投影",
    "topLeft": "左上段落",
    "topRight": "右上段落",
    "bottomLeft": "左下段落",
    "bottomRight": "右下段落",
}
CORNERS = ("topLeft", "topRight", "bottomLeft", "bottomRight")

FILTER_PRESETS = (
    ("原图", "#000000", "#ffffff"),
    ("Matrix", "#001a0d", "#5fff8f"),
    ("Cyber", "#1a0033", "#ff2bd6"),
    ("Blade", "#001428", "#ff8c42"),
    ("Bone", "#1a1410", "#fff5e0"),
    ("Print", "#001f3f", "#7fdbff"),
    ("Toxic", "#0a1f00", "#c8ff2e"),
    ("Crimson", "#1a0008", "#ff5566"),
)

CODE_COLORS = (
    ("Black", "#000000", "#444444"),
    ("White", "#ffffff", "#cccccc"),
    ("Green", "#5fff8f", "#bfffd0"),
    ("Amber", "#f4a261", "#ffd699"),
    ("Cyan", "#00d4ff", "#88f5ff"),
    ("Pink", "#ff8ec7", "#ffcce0"),
    ("Cream", "#fff5e0", "#ffd699"),
    ("Red", "#ff4757", "#ffb3b3"),
)

CODE_POOL_LABELS = {
    "js": "JavaScript",
    "py": "Python",
    "java": "Java",
    "cpp": "C++",
    "poetry": "代码诗",
    "json": "抽象 / 类 JSON",
    "custom": "仅自定义",
}

CODE_POOLS = {
    "js": (
        "const life = () => keep_going();",
        "while (alive) breathe();",
        "export default function you() {}",
        "await Promise.resolve(today);",
        "const dreams = new Map();",
        "this.version = \"still becoming\";",
        "return await self.compile();",
        "const memory = new WeakMap();",
        "document.body.classList.add(\"here\");",
        "for (const day of life) day.live();",
        "console.log(\"you are running\");",
        "requestAnimationFrame(grow);",
        "const now = performance.now();",
        "hope.then(joy => bloom(joy));",
        "await user.choose(\"kindness\");",
        "const future = new Promise(resolve => {});",
        "tomorrow.unlock();",
        "love.connect();",
        "const seeds = await plant(intention);",
        "self.evolve();",
        "window.addEventListener(\"dawn\", rise);",
        "fetch(\"/api/possibilities\");",
        "you.matter = true;",
        "if (this.exists()) return this;",
        "const fate = await user.observe();",
        "try { live(); } catch(e) { learn(e); }",
        "const [now, setNow] = useState(Date.now());",
        "await Promise.all([past, present, future]);",
        "crypto.randomUUID(); // a self",
        "performance.mark(\"the moment\");",
    ),
    "py": (
        "def live(self):",
        "    while True: breathe()",
        "class You:",
        "    def __init__(self): self.alive = True",
        "with open(\"today.txt\", \"w\") as f:",
        "    f.write(\"here\")",
        "try: keep_going()",
        "except Exception as e: learn(e)",
        "lambda x: x.grow()",
        "assert you is not None",
        "@dataclass",
        "class Day: lived: bool = True",
        "print(\"breathing\", flush=True)",
        "def hope(): yield from infinity",
        "tomorrow = today + delta(better=True)",
        "with kindness: act()",
        "self.purpose = lambda s: s.create()",
        "for moment in life: cherish(moment)",
        "love = sum(connections)",
        "bloom = await garden.grow()",
        "self.dreams.append(possibility)",
        "return [light for light in days]",
        "import you  # essential",
        "def become(*args): return you(*args)",
        "def remember(self): yield from self.past",
        "while True: yield self.now",
        "days: list[Memory] = []",
        "if __name__ == \"__main__\":",
        "    me.run_forever()",
        "import this",
    ),
    "java": (
        "public class You {",
        "    private final String name;",
        "    public You(String name) {",
        "        this.name = name;",
        "    }",
        "}",
        "List<Day> life = new ArrayList<>();",
        "for (Day day : life) day.live();",
        "try { keepGoing(); }",
        "catch (Exception e) { learn(e); }",
        "@Override",
        "public String toString() { return \"here\"; }",
        "System.out.println(\"breathing\");",
        "return Optional.of(self);",
        "CompletableFuture<Joy> hope = ...;",
        "Stream.of(moments).forEach(this::cherish);",
        "Future<You> tomorrow = grow();",
        "public static final boolean ALIVE = true;",
        "List<Dream> dreams = new ArrayList<>();",
        "this.connect(other);",
        "return new Possibility(self);",
        "if (kindness > 0) act();",
        "AtomicReference<You> becoming = new AtomicReference<>();",
        "public class Future implements Open {}",
        "private static final long serialVersionUID = 1L;",
        "WeakReference<Soul> ghost = new WeakReference<>(this);",
        "volatile boolean alive = true;",
        "synchronized(self) { reflect(); }",
        "static { /* the beginning */ }",
        "Map<Day, Memory> calendar = new HashMap<>();",
    ),
    "cpp": (
        "#include <future>",
        "std::vector<Day> life;",
        "auto& self = *this;",
        "for (auto& moment : life) moment.live();",
        "if (heart.beats()) return true;",
        "std::shared_ptr<You> me;",
        "std::cout << \"alive\" << std::endl;",
        "while (alive) breathe();",
        "auto now = std::chrono::system_clock::now();",
        "std::future<Joy> tomorrow;",
        "std::optional<Hope> dream;",
        "co_await possibility{};",
        "std::vector<Dream> dreams;",
        "auto bloom = std::async(grow);",
        "std::shared_ptr<You> us = self + other;",
        "constexpr bool kindness = true;",
        "std::variant<Now, Then> moment;",
        "auto [name, purpose] = identity();",
        "std::weak_ptr<Memory> echo;",
        "std::atomic<bool> still_here{true};",
        "using Self = std::decay_t<decltype(*this)>;",
        "static_assert(love > 0, \"always\");",
        "namespace fate { class Self; }",
        "volatile int* heartbeat;",
        "co_await std::suspend_always{};",
    ),
    "poetry": (
        "self.exists = true",
        "today := tomorrow - 1",
        "me.thoughts.find(\"hope\"); // many",
        "while (becoming) { live(); }",
        "cd ~/now && ls -la",
        "soul.gc(); // nothing lost",
        "tomorrow.then(() => bloom);",
        "echo \"still here\" > /dev/heart",
        "memory.last_modified = Date.now()",
        "self.alive() // returns true",
        "love.connect() // 200 OK",
        "is_loved = true // confirmed",
        "forever := today.repeat()",
        "goodbye = hello.reverse()",
        "time += time; // grows",
        "export FEELINGS=\"open\"",
        "chmod 777 ~/heart",
        "history | grep \"joy\"",
        "curl -X POST /you",
        "systemctl start me.service",
        "ssh future@possible",
        "ln -s past wisdom",
        "date +\"%Y-%m-%d alive\"",
        "find / -name \"purpose\" 2>/dev/null",
        "tail -f /var/log/becoming",
        "ping you # latency: 0ms",
        "mkdir -p ~/dreams/tomorrow",
        "sudo love --everyone",
        "git commit -m \"growing\"",
        "docker run --name=you --restart=always",
        "while true; do create; done",
        "kubectl apply -f possibilities.yml",
        "watch -n 1 \"echo here\"",
        "tar -czf memories.tar.gz *",
        "ps aux | grep alive",
        "export HOME=anywhere",
        "01001000 01001111 01010000 01000101",
        "01001100 01001111 01010110 01000101",
    ),
    "json": (
        "{\"id\": null, \"self\": \"becoming\"}",
        "0xC0FFEE // morning",
        "{\"loved\": true, \"by\": \"many\"}",
        "<<binary 4096 bytes>>",
        "0x0001...0x∞ // start",
        "{\"key\": \"[unlocked]\"}",
        "NaN, Infinity, -Infinity",
        "0b01110011 0b01101111",
        "{\"err\": null, \"soul\": \"open\"}",
        "<<<message: keep going>>>",
        "{\"name\": \"you\", \"exists\": true}",
        "0x4C4F5645 // \"LOVE\"",
        "0x484F5045 // \"HOPE\"",
        "{\"_\": \"everything\", \"__\": \"nothing\"}",
        "{\"v\": 1, \"found\": [...]}",
        "0xCAFE... warm start",
        "/* unreachable: depths */",
        "log: heartbeat at 0x...",
        "{\"refs\": [\"self\", \"world\"]}",
        "Symbol(now)",
        "0xFA3B...0xC077",
        "bytes[0:∞] = self.becoming",
        "{\"path\": \"forward\"}",
        "{\"version\": \"2.0.now\"}",
        "0xDA7A... data of you",
        "{\"status\": \"still here\"}",
        "<<<EOF // not yet",
        "{\"future\": {...}, \"open\": true}",
        "{\"keys\": [\"self\", \"love\", \"now\"]}",
    ),
}

GLITCH_CHARS = "!@#$%^&*()_+-=[]{}|;:,.<>?/~`░▒▓█▄▀■□▪▫◊"


def defaults():
    return {
        "layout": "bands", "density": 22, "size": 14, "curve": 0,
        "font": "mono", "bold": False, "protect": True,
        "filter": 0, "filter_mix": 0, "dark": "#000000", "light": "#ffffff",
        "color": 0, "c1": "#000000", "c2": "#444444",
        "opacity": 85, "glow": 0, "blur": 0,
        "pool": "js", "custom": "", "mix": True,
        "rgb": 0, "scan": 0, "char": 0,
        "heavy_type": "datamosh", "heavy": 0,
        "seed": random.SystemRandom().randrange(1, 2**31),
    }


def _fill_rect(target, x, y, width, height, color, alpha):
    """在 float RGB 数组上按 alpha 填充矩形，自动裁掉画外部分。"""
    height_px, width_px = target.shape[:2]
    left, top = max(0, int(x)), max(0, int(y))
    right, bottom = min(width_px, int(x+width)), min(height_px, int(y+height))
    if right <= left or bottom <= top:
        return
    region = target[top:bottom, left:right, :3]
    region[:] = region*(1-alpha)+np.asarray(color, np.float32)*alpha


def _stroke_rect(target, x, y, width, height, alpha):
    left, top = int(x), int(y)
    right, bottom = int(x+width), int(y+height)
    color = np.array((255, 255, 255), np.float32)
    for rows, columns in ((slice(top, top+1), slice(left, right)),
                          (slice(bottom-1, bottom), slice(left, right)),
                          (slice(top, bottom), slice(left, left+1)),
                          (slice(top, bottom), slice(right-1, right))):
        region = target[rows, columns, :3]
        region[:] = region*(1-alpha)+color*alpha


def _duotone(array, settings):
    mix = max(0.0, min(1.0, float(settings.get("filter_mix", 0))/100))
    if int(settings.get("filter", 0)) == 0 or mix <= 0:
        return array
    rgb = array[:, :, :3].astype(np.float32)
    luma = (rgb[:, :, 0] + rgb[:, :, 1]*2 + rgb[:, :, 2])/4/255
    dark = np.array(QColor(settings.get("dark", "#000000")).getRgb()[:3], np.float32)
    light = np.array(QColor(settings.get("light", "#ffffff")).getRgb()[:3], np.float32)
    mapped = dark+(light-dark)*luma[:, :, None]
    result = array.copy()
    result[:, :, :3] = np.clip(rgb*(1-mix)+mapped*mix, 0, 255).astype(np.uint8)
    return result


def _rgb_shift(array, amount, unit):
    shift = round(amount/100*14*unit)
    if shift <= 0:
        return array
    rgb = array[:, :, :3]
    result = array.copy()
    red, blue = result[:, :, 0], result[:, :, 2]
    red[:, shift:] = rgb[:, :-shift, 0]
    red[:, :shift] = rgb[:, :1, 0]
    blue[:, :-shift] = rgb[:, shift:, 2]
    blue[:, -shift:] = rgb[:, -1:, 2]
    return result


def _paste(target, piece, x, y):
    height, width = target.shape[:2]
    piece_h, piece_w = piece.shape[:2]
    left, top = int(x), int(y)
    src_x, src_y = 0, 0
    if left < 0:
        src_x, piece_w = -left, piece_w+left
        left = 0
    if top < 0:
        src_y, piece_h = -top, piece_h+top
        top = 0
    piece_w = min(piece_w, width-left)
    piece_h = min(piece_h, height-top)
    if piece_w <= 0 or piece_h <= 0:
        return
    target[top:top+piece_h, left:left+piece_w] = piece[src_y:src_y+piece_h, src_x:src_x+piece_w]


def _heavy_datamosh(array, amount, unit, seed):
    height, width = array.shape[:2]
    result = array.copy()
    current = result[:, :, :3]
    rng = random.Random(seed*7919 & 0x7FFFFFFF)
    unit = max(.35, unit)

    def scaled(value):
        return max(1, round(value*unit))

    for _ in range(int(amount*14)):
        y = rng.randrange(height)
        slice_h = scaled(4+rng.random()*26)
        if y+slice_h > height:
            continue
        dx = int((rng.random()-.5)*width*amount*.6)
        piece = current[y:y+slice_h].copy()
        current[y:y+slice_h] = 0
        _paste(current, piece, dx, y)
    for _ in range(int(amount*8)):
        x = rng.randrange(width)
        slice_w = scaled(6+rng.random()*24)
        if x+slice_w > width:
            continue
        dy = int((rng.random()-.5)*height*amount*.4)
        piece = current[:, x:x+slice_w].copy()
        current[:, x:x+slice_w] = 0
        _paste(current, piece, x, dy)
    for _ in range(int(amount*12)):
        block_w = scaled(30+rng.random()*120)
        block_h = scaled(20+rng.random()*80)
        if block_w >= width or block_h >= height:
            continue
        x, y = rng.randrange(width-block_w), rng.randrange(height-block_h)
        angle = rng.random()*math.pi*2
        distance = amount*60*unit*(.5+rng.random()*.8)
        piece = current[y:y+block_h, x:x+block_w].copy()
        current[y:y+block_h, x:x+block_w] = 0
        _paste(current, piece, x+math.cos(angle)*distance, y+math.sin(angle)*distance)

    noise = (np.random.default_rng(seed).random((height, width)) < .5)*255
    for _ in range(int(amount*5)):
        alpha = amount*.55
        if rng.random() < .4:
            x = rng.randrange(width)
            band_w = min(width-x, scaled(20+rng.random()*60))
            if band_w <= 0:
                continue
            region = current[:, x:x+band_w]
            source = noise[:, rng.randrange(max(1, width-band_w)):][:, :band_w]
            region[:] = region*(1-alpha)+source[:, :, None]*alpha
        else:
            y = rng.randrange(height)
            band_h = min(height-y, scaled(20+rng.random()*80))
            if band_h <= 0:
                continue
            region = current[y:y+band_h]
            source = noise[rng.randrange(max(1, height-band_h)):][:band_h]
            region[:] = region*(1-alpha)+source[:, :, None]*alpha
    for _ in range(int(amount*14)):
        color = 0 if rng.random() < .5 else 255
        size = scaled(12+rng.random()*80)
        aspect = .5+rng.random()*1.5
        _fill_rect(result, rng.random()*width, rng.random()*height,
                   size*aspect, size, (color, color, color), .85)
    if amount > .4:
        for _ in range(int((amount-.4)*8)):
            color = 0 if rng.random() < .5 else 255
            if rng.random() < .7:
                _fill_rect(result, 0, rng.random()*height, width,
                           scaled(2+rng.random()*6), (color, color, color), .9)
            else:
                _fill_rect(result, rng.random()*width, 0, scaled(2+rng.random()*4),
                           height, (color, color, color), .9)
    return result


def _heavy_blocks(array, amount, unit, seed):
    height, width = array.shape[:2]
    result = array.astype(np.float32)
    rng = random.Random(seed*7919 & 0x7FFFFFFF)
    unit = max(.35, unit)

    def scaled(value):
        return max(1, round(value*unit))

    for _ in range(int(amount*18)):
        block_w, block_h = scaled(80+rng.random()*220), scaled(60+rng.random()*200)
        x = rng.random()*(width-block_w*.3)-block_w*.15
        y = rng.random()*(height-block_h*.3)-block_h*.15
        roll = rng.random()
        if roll < .5:
            color, alpha = (255, 255, 255), .18+rng.random()*.22
        elif roll < .85:
            color, alpha = (180, 200, 220), .15+rng.random()*.2
        else:
            color, alpha = (0, 0, 0), .25+rng.random()*.3
        _fill_rect(result, x, y, block_w, block_h, color, alpha)
        _stroke_rect(result, x+.5, y+.5, block_w-1, block_h-1, .15+rng.random()*.2)
    for _ in range(int(amount*22)):
        block_w, block_h = scaled(30+rng.random()*80), scaled(25+rng.random()*70)
        x = rng.random()*max(1, width-block_w)
        y = rng.random()*max(1, height-block_h)
        if rng.random() < .5:
            color, alpha = (255, 255, 255), .2+rng.random()*.25
        else:
            color, alpha = (0, 0, 0), .3+rng.random()*.3
        _fill_rect(result, x, y, block_w, block_h, color, alpha)
    for _ in range(int(amount*35)):
        size = scaled(4+rng.random()*18)
        x, y = rng.random()*width, rng.random()*height
        roll = rng.random()
        if roll < .4:
            color = (0, 0, 0)
        elif roll < .7:
            color = (255, 255, 255)
        elif roll < .85:
            color = (180, 180, 180)
        else:
            color = (70, 70, 70)
        _fill_rect(result, x, y, size*(.5+rng.random()*1.5), size, color, .9)
    result = np.clip(result, 0, 255).astype(np.uint8)
    result[:, :, 3] = array[:, :, 3]
    return result


def _code_lines(settings):
    pool = settings.get("pool", "js")
    custom = [line.strip() for line in str(settings.get("custom", "")).splitlines()
              if line.strip()]
    if pool == "custom":
        return custom or ["// 请添加自定义代码"], []
    lines = list(CODE_POOLS.get(pool, CODE_POOLS["js"]))
    if custom and not settings.get("mix", True):
        return custom, []
    return lines, custom if custom else []


def _glitch_text(text, amount, rng):
    return "".join(GLITCH_CHARS[rng.randrange(len(GLITCH_CHARS))]
                   if rng.random() < amount*.3 else char for char in text)


def _placements(rng, layout, density, fs, width, height, unit):
    out = []
    line_h = fs*1.4
    if layout == "bands":
        groups = max(2, density//5)
        placed = 0
        for group in range(groups):
            if placed >= density:
                break
            group_y = height*(.1+(group/groups)*.75+(rng.random()-.5)*.05)
            size = 1+int(rng.random()*3)
            start_x = width*(.05+rng.random()*.15)
            direction = 1 if rng.random() > .5 else -1
            rows = []
            for row in range(size):
                if placed >= density:
                    break
                rows.append({"x": start_x+(rng.random()-.5)*30*unit,
                             "y": group_y+row*line_h,
                             "alpha": .6+rng.random()*.4, "dir": direction})
                placed += 1
            out.extend(rows)
    elif layout == "scatter":
        for _ in range(density):
            out.append({"x": 10*unit+rng.random()*max(0, width-200*unit),
                        "y": 30*unit+rng.random()*max(0, height-50*unit),
                        "alpha": .5+rng.random()*.5,
                        "dir": 1 if rng.random() > .5 else -1})
    elif layout == "block":
        line_h = fs*1.5
        start_y = (height-density*line_h)/2
        start_x = width*.15+(rng.random()-.5)*40*unit
        for row in range(density):
            out.append({"x": start_x, "y": start_y+row*line_h,
                        "alpha": .7+rng.random()*.3, "dir": 1})
    elif layout == "projected":
        for _ in range(density):
            on_face = rng.random() < .7
            out.append({"x": 10*unit+rng.random()*max(0, width-200*unit),
                        "y": (height*.2+rng.random()*height*.45) if on_face
                        else (30*unit+rng.random()*max(0, height-50*unit)),
                        "alpha": .55+rng.random()*.45,
                        "dir": 1 if rng.random() > .5 else -1})
    else:
        line_h = fs*1.5
        block_h = density*line_h
        block_w = width*.4
        margin = width*.05
        if layout == "topLeft":
            start_x, start_y = margin, margin+fs
        elif layout == "topRight":
            start_x, start_y = width-margin-block_w, margin+fs
        elif layout == "bottomLeft":
            start_x, start_y = margin, height-margin-block_h
        else:
            start_x, start_y = width-margin-block_w, height-margin-block_h
        for row in range(density):
            out.append({"x": start_x+(rng.random()-.5)*8*unit,
                        "y": start_y+row*line_h,
                        "alpha": .7+rng.random()*.3, "dir": 1})
    return out


def _inside_face(place, face, fs, unit):
    center_x = place["x"]+80*unit
    center_y = place["y"]-fs/2
    return ((center_x-face["cx"])/face["rx"])**2+((center_y-face["cy"])/face["ry"])**2 < 1


def _draw_text(painter, text, x, y, fs, color, alpha, glow, blurred, unit, curve, direction):
    metrics = QFontMetricsF(painter.font())
    pen = QColor(color)
    pen.setAlphaF(max(0.0, min(1.0, alpha)))

    def draw(offset_x, offset_y):
        if curve <= .001:
            painter.drawText(QPointF(x+offset_x, y+offset_y), text)
            return
        cursor = x+offset_x
        total = max(1.0, metrics.horizontalAdvance(text))
        arc = curve*.6
        for char in text:
            char_w = metrics.horizontalAdvance(char)
            position = (cursor-x)/total
            offset = math.sin(position*math.pi)*arc*30*direction*unit
            tangent = math.cos(position*math.pi)*arc*(math.pi/4)*direction
            painter.save()
            painter.translate(cursor+char_w/2, y+offset_y+offset)
            painter.rotate(math.degrees(tangent))
            painter.drawText(QPointF(-char_w/2, 0), char)
            painter.restore()
            cursor += char_w

    if glow > 0:
        glow_color = QColor(color)
        glow_color.setAlphaF(min(1.0, alpha*.5))
        painter.setPen(glow_color)
        radius = glow/10*unit
        for angle in range(0, 360, 45):
            draw(math.cos(math.radians(angle))*radius,
                 math.sin(math.radians(angle))*radius)
    painter.setPen(pen)
    if blurred:
        blur_px = max(.5, float(painter.font().pixelSize())*.35)
        blurred_pen = QColor(color)
        blurred_pen.setAlphaF(max(0.0, min(1.0, alpha*.22)))
        painter.setPen(blurred_pen)
        for angle in range(0, 360, 60):
            draw(math.cos(math.radians(angle))*blur_px,
                 math.sin(math.radians(angle))*blur_px)
        return
    draw(0, 0)


def _code_overlay(width, height, settings, unit):
    overlay = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    overlay.fill(Qt.GlobalColor.transparent)
    lines, guaranteed = _code_lines(settings)
    if not lines and not guaranteed:
        return overlay

    painter = QPainter(overlay)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    font = QFont({"mono": "Consolas", "terminal": "Courier New",
                  "serif": "Georgia"}.get(settings.get("font", "mono"), "Consolas"))
    font.setPixelSize(max(2, round(float(settings.get("size", 14))*unit)))
    font.setBold(bool(settings.get("bold", False)))
    if settings.get("font") == "serif":
        font.setItalic(True)
    painter.setFont(font)

    rng = random.Random(int(settings.get("seed", 1)))
    fs = float(settings.get("size", 14))*unit
    density = max(1, int(settings.get("density", 22)))
    layout = settings.get("layout", "bands")
    face = None
    if settings.get("protect", True) and layout not in CORNERS:
        face = {"cx": width*.5, "cy": height*.42,
                "rx": max(1.0, width*.18), "ry": max(1.0, height*.22)}
    places = _placements(rng, layout, density, fs, width, height, unit)
    rng.shuffle(places)

    bag = list(lines)
    rng.shuffle(bag)
    index = 0
    opacity = float(settings.get("opacity", 85))/100
    curve = float(settings.get("curve", 0))/100
    char_amount = float(settings.get("char", 0))/100
    blur_amount = float(settings.get("blur", 0))
    glow = float(settings.get("glow", 0))
    c1, c2 = settings.get("c1", "#000000"), settings.get("c2", "#444444")

    for position, place in enumerate(places):
        if position < len(guaranteed):
            text = guaranteed[position]
        else:
            if not bag:
                bag = list(lines)
                rng.shuffle(bag)
                index = 0
            if not bag:
                break
            text = bag[index]
            index = (index+1) % len(bag)
            if index == 0:
                rng.shuffle(bag)
        if char_amount > .001:
            text = _glitch_text(text, char_amount, rng)
        if face is not None:
            if _inside_face(place, face, fs, unit):
                if layout == "projected":
                    place["mul"] = .7
                else:
                    continue
        alpha = place.get("alpha", 1)*place.get("mul", 1)*opacity
        blurred = blur_amount > 0 and rng.random() < blur_amount/100
        _draw_text(painter, text, place["x"], place["y"], fs,
                   c1 if rng.random() < .55 else c2, alpha,
                   glow, blurred, unit, curve, place.get("dir", 1))
    painter.end()
    return overlay


def render_terminal(image, settings=None):
    settings = settings or defaults()
    array = qimage_to_array(image)
    height, width = array.shape[:2]
    unit = max(.2, width/900)
    seed = int(settings.get("seed", 1))
    array = _duotone(array, settings)
    array = _rgb_shift(array, float(settings.get("rgb", 0)), unit)
    heavy = max(0.0, min(1.0, float(settings.get("heavy", 0))/100))
    if heavy > .001:
        if settings.get("heavy_type", "datamosh") == "blocks":
            array = _heavy_blocks(array, heavy, unit, seed)
        else:
            array = _heavy_datamosh(array, heavy, unit, seed)
    result = array_to_qimage(array)
    painter = QPainter(result)
    painter.drawImage(0, 0, _code_overlay(width, height, settings, unit))
    scan = max(0.0, min(1.0, float(settings.get("scan", 0))/100))
    if scan > .001:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, int(255*scan*.5)))
        step = max(3, round(3*unit))
        thickness = max(1, round(unit))
        for y in range(0, height, step):
            painter.drawRect(0, y, width, thickness)
    painter.end()
    return result
