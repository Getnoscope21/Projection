"""Paint the window's cloud background: web/clouds.jpg.

A cloud bank built from many softly lit puffs, with the edges then stirred by
noise to give the curls. Change SEED for other clouds, then run:
    .venv\\Scripts\\python tools\\make_background.py
"""
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUTPUT = Path(__file__).resolve().parent.parent / "web" / "clouds.jpg"
SEED = 7
SIZE = (420, 760)          # painted small, then enlarged
SKY_TOP, SKY_BOTTOM = (205, 210, 219), (233, 228, 225)
SHADE, LIGHT = (196, 199, 207), (255, 254, 252)

# The cloud bank: (x, y, spread, puff radius, how many), as shares of the width.
MASSES = [
    (0.92, 0.10, 0.20, 0.13, 14),      # faint bank, top right
    (0.05, 0.12, 0.20, 0.17, 40),
    (0.28, 0.45, 0.20, 0.17, 40),
    (0.48, 0.70, 0.24, 0.18, 55),
    (0.62, 0.98, 0.20, 0.16, 35),
    (0.15, 1.15, 0.28, 0.20, 55),
    (0.36, 1.42, 0.34, 0.21, 55),
    (0.10, 1.70, 0.36, 0.21, 45),
]

rng = random.Random(SEED)
GRID = [[rng.random() for _ in range(256)] for _ in range(256)]


def noise(x: float, y: float) -> float:
    xi, yi = math.floor(x), math.floor(y)
    fx, fy = x - xi, y - yi
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    top, bottom = GRID[yi & 255], GRID[(yi + 1) & 255]
    a, b = top[xi & 255], top[(xi + 1) & 255]
    c, d = bottom[xi & 255], bottom[(xi + 1) & 255]
    return (a + (b - a) * fx) * (1 - fy) + (c + (d - c) * fx) * fy


def layers(x: float, y: float, count: int = 5) -> float:
    total, weight, size = 0.0, 0.5, 1.0
    for _ in range(count):
        total += weight * noise(x * size, y * size)
        weight *= 0.52
        size *= 2.03
    return total


def puff_sprite(side: int = 192) -> Image.Image:
    """One round puff: lit from the upper right, shaded below, with soft edges."""
    sprite = Image.new("RGBA", (side, side))
    pixels = sprite.load()
    for j in range(side):
        for i in range(side):
            x, y = 2 * i / side - 1, 2 * j / side - 1
            distance = math.hypot(x, y)
            if distance >= 1:
                continue
            lit = min(max(0.62 + 0.55 * (0.45 * x - 0.85 * y), 0.0), 1.0)
            colour = tuple(round(a + (b - a) * lit) for a, b in zip(SHADE, LIGHT))
            edge = min((1 - distance) / 0.45, 1.0)
            pixels[i, j] = colour + (round(225 * edge * edge * (3 - 2 * edge)),)
    return sprite


def paint_puffs(width: int, height: int) -> Image.Image:
    sky = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(sky)
    for j in range(height):
        t = j / height
        draw.line([(0, j), (width, j)], fill=tuple(
            round(a + (b - a) * t) for a, b in zip(SKY_TOP, SKY_BOTTOM)) + (255,))
    sprite = puff_sprite()
    for cx, cy, spread, radius, count in MASSES:
        puffs = []
        for _ in range(count):
            x = (cx + rng.gauss(0, spread * 0.55)) * width
            y = (cy + rng.gauss(0, spread * 0.55)) * width
            puffs.append((y, x, radius * width * rng.uniform(0.35, 1.0)))
        for y, x, r in sorted(puffs):          # upper ones first, so they overlap
            side = max(int(2 * r), 4)
            small = sprite.resize((side, side), Image.BILINEAR)
            layer = Image.new("RGBA", (width, height))
            layer.paste(small, (int(x - r), int(y - r)))
            sky = Image.alpha_composite(sky, layer)
    return sky.convert("RGB")


def stir(image: Image.Image) -> Image.Image:
    """Move each pixel a little, by noise: ragged edges and small curls."""
    width, height = image.size
    source = image.load()
    result = Image.new("RGB", image.size)
    target = result.load()
    for j in range(height):
        for i in range(width):
            x, y = i / 46, j / 46
            bend_x = layers(x + 1.7, y + 9.2, 4)
            bend_y = layers(x + 8.3, y + 2.8, 4)
            dx = (layers(x + 3.0 * bend_x, y + 3.0 * bend_y, 4) - 0.5) * 46
            dy = (layers(x + 5.2 + 3.0 * bend_y, y + 1.3 + 3.0 * bend_x, 4) - 0.5) * 46
            target[i, j] = source[min(max(int(i + dx), 0), width - 1),
                                  min(max(int(j + dy), 0), height - 1)]
    return result


def main():
    image = stir(paint_puffs(*SIZE))
    image = image.resize((SIZE[0] * 2, SIZE[1] * 2), Image.BICUBIC)
    image = image.filter(ImageFilter.GaussianBlur(1.4))
    OUTPUT.parent.mkdir(exist_ok=True)
    image.save(OUTPUT, quality=86)
    print("Wrote", OUTPUT)


if __name__ == "__main__":
    main()
