"""Иллюстрации для демо-постов. Рисуются кодом, чтобы не тащить в репозиторий чужие фотографии."""

import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

SIZES = [(1620, 1620), (1620, 2025), (1620, 2025), (1620, 1215)]


def rgb(value: str) -> tuple[int, int, int]:
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def gradient(w, h, stops) -> Image.Image:
    """stops: [(позиция 0..1, цвет)] сверху вниз"""
    strip = Image.new("RGB", (1, 256))
    for y in range(256):
        t = y / 255
        for (p1, c1), (p2, c2) in zip(stops, stops[1:]):
            if t <= p2:
                strip.putpixel((0, y), mix(c1, c2, max(0, (t - p1) / (p2 - p1))))
                break
    return strip.resize((w, h), Image.Resampling.BICUBIC)


def glow(image, x, y, r, color, strength=0.8):
    """Мягкий свет. Считаем на маленькой маске: размытие на полном размере слишком медленное."""
    w, h = image.size
    mask = Image.new("L", (w // 10, h // 10))
    ImageDraw.Draw(mask).ellipse([(x - r) / 10, (y - r) / 10, (x + r) / 10, (y + r) / 10], fill=round(255 * strength))
    mask = mask.filter(ImageFilter.GaussianBlur(r / 16)).resize((w, h), Image.Resampling.BICUBIC)
    image.paste(Image.new("RGB", (w, h), color), (0, 0), mask)


def grain(image, amount=0.022):
    noise = Image.effect_noise(image.size, 60).convert("RGB")
    return Image.blend(image, ImageChops.overlay(image, noise), amount * 4)


def ridge(rnd, w, level, height, rough):
    """Линия хребта: сумма волн разной длины"""
    waves = [(rnd.uniform(0.6, 1.4) * 2 ** k, rnd.uniform(0, 6.28), rough ** k) for k in range(8)]
    total = sum(a for *_, a in waves)
    return [
        (x, level + height * sum(a * (1 - 2 * abs(math.sin(f * x / w * 3.1 + p))) for f, p, a in waves) / total)
        for x in range(0, w + 6, 6)
    ]


AIR = [  # верх неба, горизонт, солнце, ближний план
    ("#2b4a72", "#f0b48a", "#ffe9c9", "#101b2b"), ("#5e86ad", "#e6ddd2", "#fffaf0", "#1c3040"),
    ("#1d2c4f", "#c7798a", "#ffd9b8", "#0d1324"), ("#3b6a86", "#cfe0dd", "#ffffff", "#12303a"),
    ("#6f7f9c", "#f3d9c4", "#fff3e0", "#262b3d"), ("#12203c", "#3f6f94", "#dcecf5", "#070d18"),
]


def mountains(rnd, w, h):
    top, horizon, sun, near = map(rgb, rnd.choice(AIR))
    image = gradient(w, h, [(0, top), (0.6, horizon), (1, horizon)])
    sx, sy = rnd.uniform(0.2, 0.8) * w, rnd.uniform(0.28, 0.46) * h
    glow(image, sx, sy, w * 0.34, sun, 0.55)
    r = w * rnd.uniform(0.025, 0.05)
    ImageDraw.Draw(image).ellipse([sx - r, sy - r, sx + r, sy + r], fill=mix(sun, (255, 255, 255), 0.5))
    layers = 7
    for i in range(layers):
        t = i / (layers - 1)
        color = mix(mix(top, horizon, 0.75), near, t ** 0.75)
        mask = Image.new("L", (w, h))
        line = ridge(rnd, w, h * (0.47 + 0.43 * t), h * (0.07 + 0.07 * t), 0.52)
        ImageDraw.Draw(mask).polygon([(0, h), *line, (w, h)], fill=255)
        # К подножию слой светлеет: так между хребтами появляется туман
        mist = gradient(w, h, [(0, color), (0.45 + 0.4 * t, color), (min(1, 0.68 + 0.4 * t), mix(color, horizon, 0.55 * (1 - t))), (1.01, color)])
        image.paste(mist, (0, 0), mask)
    return image


def sea(rnd, w, h):
    top, horizon, sun, near = map(rgb, rnd.choice(AIR))
    line = round(h * rnd.uniform(0.46, 0.6))
    image = gradient(w, h, [(0, top), (line / h, horizon), (1, horizon)])
    sx, r = rnd.uniform(0.3, 0.7) * w, w * rnd.uniform(0.05, 0.09)
    sy = line - r * rnd.uniform(0.3, 1.8)
    glow(image, sx, sy, w * 0.36, sun, 0.6)
    ImageDraw.Draw(image).ellipse([sx - r, sy - r, sx + r, sy + r], fill=mix(sun, (255, 255, 255), 0.4))
    image.paste(gradient(w, h - line, [(0, mix(horizon, top, 0.45)), (1, mix(top, near, 0.75))]), (0, line))
    shine = Image.new("L", (w, h))
    draw = ImageDraw.Draw(shine)
    for _ in range(900):
        t = rnd.random() ** 1.6
        y, spread = line + 3 + t * (h - line), r * (0.9 + 3.2 * t)
        x, length = sx + rnd.gauss(0, spread * 0.55), rnd.uniform(8, 40) * (0.6 + 3.5 * t)
        draw.line([(x - length, y), (x + length, y)], fill=round(rnd.uniform(60, 210) * (1 - t * 0.7)), width=round(2 + 5 * t))
    image.paste(Image.new("RGB", (w, h), sun), (0, 0), shine.filter(ImageFilter.GaussianBlur(1.6)))
    return image


def dunes(rnd, w, h):
    sky, pale, light, dark = map(rgb, rnd.choice([
        ("#8fb0c4", "#f1dfcb", "#e3a876", "#6f3d2c"), ("#33415f", "#e2a183", "#c9744f", "#3a1d25"),
        ("#b9c8cf", "#f4ece0", "#dcc3a0", "#7d6450")]))
    image = gradient(w, h, [(0, sky), (0.5, pale), (1, pale)])
    for i in range(5):
        t = i / 4
        level, amp, f, p = h * (0.45 + 0.42 * t), h * 0.06 * (1 + t), rnd.uniform(2, 4.5), rnd.uniform(0, 6.28)
        line = [(x, level + amp * math.sin(f * x / w + p) + amp * 0.35 * math.sin(2.3 * f * x / w + p * 2)) for x in range(0, w + 8, 8)]
        mask = Image.new("L", (w, h))
        ImageDraw.Draw(mask).polygon([(0, h), *line, (w, h)], fill=255)
        tone = mix(mix(pale, light, 0.35 + 0.65 * t), dark, 0.12 * i)
        side = gradient(h, w, [(0, mix(tone, dark, 0.5)), (rnd.uniform(0.35, 0.65), tone), (1, mix(tone, pale, 0.3))])
        image.paste(side.transpose(Image.Transpose.ROTATE_90).resize((w, h)), (0, 0), mask)
    return image


def record(rnd, w, h):
    back, deep, label = map(rgb, rnd.choice([
        ("#b4532f", "#5e2417", "#f0c48a"), ("#23404c", "#0c1a21", "#d98f5c"), ("#cdb892", "#8a744e", "#a43f2d"), ("#4b3350", "#1d1222", "#e6b0a0")]))
    image = gradient(w, h, [(0, back), (1, mix(back, deep, 0.8))])
    cx, cy, r = w * rnd.uniform(0.35, 0.75), h * rnd.uniform(0.45, 0.65), w * rnd.uniform(0.5, 0.62)
    glow(image, cx + w * 0.04, cy + w * 0.05, r * 1.02, deep, 0.9)
    draw = ImageDraw.Draw(image)
    circle = lambda q, **kw: draw.ellipse([cx - q, cy - q, cx + q, cy + q], **kw)
    circle(r, fill=(17, 17, 19))
    q = r * 0.97
    while q > r * 0.4:
        circle(q, outline=(rnd.randint(22, 40),) * 3, width=2)
        q -= rnd.choice([4, 5, 5, 6, 16 if rnd.random() < 0.06 else 5])
    beam = Image.new("L", (w, h))
    beam_draw, angle = ImageDraw.Draw(beam), rnd.uniform(0, 180)
    for side in (0, 180):
        beam_draw.pieslice([cx - r, cy - r, cx + r, cy + r], angle + side - 13, angle + side + 13, fill=80)
    disc = Image.new("L", (w, h))
    ImageDraw.Draw(disc).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    beam = ImageChops.multiply(beam.resize((w // 8, h // 8)).filter(ImageFilter.GaussianBlur(9)).resize((w, h)), disc)
    image.paste(Image.new("RGB", (w, h), (235, 235, 240)), (0, 0), beam)
    circle(r * 0.34, fill=label)
    circle(r * 0.31, outline=mix(label, deep, 0.4), width=3)
    circle(r * 0.16, outline=mix(label, deep, 0.4), width=2)
    circle(r * 0.028, fill=mix(back, deep, 0.5))
    return image


def table(rnd, w, h):
    cloth, shade, soup, rich = map(rgb, rnd.choice([
        ("#d9cfc0", "#8d7f6c", "#d9632f", "#a63a1b"), ("#2f3b3a", "#131b1a", "#e0a63a", "#b4701d"),
        ("#b9c4bd", "#6f7f77", "#7f9a4a", "#4d6a2c"), ("#8c3f30", "#4a1b14", "#f0dcb4", "#d7b277")]))
    image = gradient(w, h, [(0, mix(cloth, (255, 255, 255), 0.12)), (1, mix(cloth, shade, 0.35))])
    cx, cy, r = w * rnd.uniform(0.42, 0.6), h * rnd.uniform(0.42, 0.56), w * rnd.uniform(0.33, 0.39)
    glow(image, cx + w * 0.05, cy + w * 0.07, r * 1.05, shade, 0.95)
    draw = ImageDraw.Draw(image)

    def circle(q, color, dx=0.0, dy=0.0):
        draw.ellipse([cx + dx - q, cy + dy - q, cx + dx + q, cy + dy + q], fill=color)

    plate = rgb("#f3efe8")
    circle(r, mix(plate, shade, 0.22))
    circle(r * 0.985, plate, -3, -4)
    circle(r * 0.76, mix(plate, shade, 0.3))
    circle(r * 0.74, mix(soup, rich, 0.45))
    circle(r * 0.715, soup, 2, 4)
    for _ in range(11):
        a, d, q = rnd.uniform(0, 6.28), r * 0.55 * rnd.random() ** 0.6, r * rnd.uniform(0.05, 0.1)
        dx, dy = d * math.cos(a), d * math.sin(a)
        circle(q * 1.06, mix(soup, rich, 0.75), dx + 4, dy + 6)
        circle(q, mix(rich, soup, 0.15), dx, dy)
        circle(q * 0.3, mix(soup, (255, 255, 255), 0.55), dx - q * 0.35, dy - q * 0.4)
    for _ in range(12):
        a, d, turn, size = rnd.uniform(0, 6.28), r * 0.5 * rnd.random(), rnd.uniform(0, 6.28), r * rnd.uniform(0.07, 0.12)
        leaf = []
        for k in range(21):
            u = k / 20 * 2
            s, side = (u, 1) if u <= 1 else (2 - u, -1)
            px, py = (s - 0.5) * 2 * size, side * math.sin(s * math.pi) * size * 0.42
            leaf.append((cx + d * math.cos(a) + px * math.cos(turn) - py * math.sin(turn),
                         cy + d * math.sin(a) + px * math.sin(turn) + py * math.cos(turn)))
        draw.polygon(leaf, fill=mix(rgb("#4f7a3a"), rgb("#86a85a"), rnd.random()))
    return image


def track(rnd, w, h):
    lane, dark = map(rgb, rnd.choice([("#c4553a", "#7a2c22"), ("#3f78a8", "#1d3f63"), ("#d07a4a", "#8a3f26")]))
    image = gradient(w, h, [(0, mix(lane, (255, 220, 190), 0.3)), (1, mix(lane, dark, 0.55))])
    draw = ImageDraw.Draw(image)
    cx, cy, step = w * rnd.uniform(-0.5, -0.2), h * rnd.uniform(1.0, 1.25), w * rnd.uniform(0.13, 0.17)
    for i in range(14):
        q = w * 0.55 + i * step
        draw.ellipse([cx - q, cy - q, cx + q, cy + q], outline=rgb("#f4ece4"), width=11)
    shade = Image.new("L", (w, h))
    start, width = rnd.uniform(0.1, 0.5) * w, w * rnd.uniform(0.25, 0.45)
    ImageDraw.Draw(shade).polygon([(start, 0), (start + width, 0), (start + width - w * 0.5, h), (start - w * 0.5, h)], fill=95)
    image.paste(Image.new("RGB", (w, h), mix(dark, (0, 0, 0), 0.5)), (0, 0), shade.filter(ImageFilter.GaussianBlur(5)))
    return image


def lights(rnd, w, h):
    back, a, b = map(rgb, rnd.choice([("#0e1a2b", "#f2a45c", "#5fa8d8"), ("#16131f", "#e8836b", "#f3cf8e"), ("#0b1f22", "#6fc7b4", "#f0d9a0")]))
    image = gradient(w, h, [(0, mix(back, (0, 0, 0), 0.4)), (0.6, back), (1, mix(back, a, 0.18))])
    for size, count, blur in ((0.15, 12, 16), (0.08, 22, 6), (0.035, 34, 2)):
        mask = Image.new("L", (w, h))
        draw = ImageDraw.Draw(mask)
        color = rnd.choice([a, b])
        for _ in range(count):
            x, y, q = rnd.uniform(0, w), rnd.gauss(h * 0.55, h * 0.2), w * size * rnd.uniform(0.5, 1)
            level = rnd.randint(40, 135)
            draw.ellipse([x - q, y - q, x + q, y + q], fill=level, outline=min(255, level + 45), width=4)
        image = ImageChops.screen(image, Image.composite(
            Image.new("RGB", (w, h), color), Image.new("RGB", (w, h)), mask.filter(ImageFilter.GaussianBlur(blur))))
    return image


SCENES = {1: (mountains, sea, dunes), 2: (sea, mountains, dunes), 3: (table,), 4: (lights,), 5: (track,), 6: (record,)}


def draw(rnd: random.Random, category_id: int) -> Image.Image:
    return grain(rnd.choice(SCENES[category_id])(rnd, *rnd.choice(SIZES)))
