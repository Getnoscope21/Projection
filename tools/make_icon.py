"""Draw the app icon: a small tablet projecting onto a large screen.

Writes assets/icon.svg (GitHub, T3 Code) and assets/icon.ico (Windows) from the
same shapes. Edit the numbers below, then run:
    .venv\\Scripts\\python tools\\make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ASSETS = Path(__file__).resolve().parent.parent / "assets"

# All coordinates are on a 64 x 64 canvas.
TOP, BOTTOM = (20, 184, 166), (17, 94, 140)       # background gradient
WHITE = (255, 255, 255)
BACKGROUND_RADIUS = 14
BEAM = [(19, 40), (23, 11), (56, 38), (23, 52)]   # light from tablet to screen
BEAM_OPACITY = 0.30
SCREEN = (23, 11, 56, 38)                         # left, top, right, bottom
SCREEN_RADIUS = 4
TABLET = (8, 36, 23, 56)
TABLET_RADIUS = 3.5
TABLET_GLASS = (11, 40, 20, 51)


def hex_color(color):
    return "#%02x%02x%02x" % color


def svg() -> str:
    def rect(box, radius, fill):
        left, top, right, bottom = box
        return (f'  <rect x="{left}" y="{top}" width="{right - left}" '
                f'height="{bottom - top}" rx="{radius}" fill="{fill}"/>')

    points = " ".join(f"{x},{y}" for x, y in BEAM)
    return "\n".join([
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">',
        '  <linearGradient id="g" x1="0" y1="0" x2="0" y2="1">',
        f'    <stop offset="0" stop-color="{hex_color(TOP)}"/>',
        f'    <stop offset="1" stop-color="{hex_color(BOTTOM)}"/>',
        '  </linearGradient>',
        rect((0, 0, 64, 64), BACKGROUND_RADIUS, "url(#g)"),
        f'  <polygon points="{points}" fill="#ffffff" fill-opacity="{BEAM_OPACITY}"/>',
        rect(SCREEN, SCREEN_RADIUS, "#ffffff"),
        rect(TABLET, TABLET_RADIUS, "#ffffff"),
        rect(TABLET_GLASS, 1, hex_color(BOTTOM)),
        "</svg>",
        "",
    ])


def render(size: int) -> Image.Image:
    """The same drawing as a bitmap, made large and scaled down for smoothness."""
    scale = 16
    side = 64 * scale

    def s(values):
        return [v * scale for v in values]

    gradient = Image.new("RGBA", (side, side))
    paint = ImageDraw.Draw(gradient)
    for y in range(side):
        mix = y / (side - 1)
        paint.line([(0, y), (side, y)], fill=tuple(
            round(a + (b - a) * mix) for a, b in zip(TOP, BOTTOM)) + (255,))

    beam = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    ImageDraw.Draw(beam).polygon([tuple(s(p)) for p in BEAM],
                                 fill=WHITE + (round(255 * BEAM_OPACITY),))
    gradient = Image.alpha_composite(gradient, beam)

    draw = ImageDraw.Draw(gradient)
    draw.rounded_rectangle(s(SCREEN), SCREEN_RADIUS * scale, fill=WHITE)
    draw.rounded_rectangle(s(TABLET), TABLET_RADIUS * scale, fill=WHITE)
    draw.rounded_rectangle(s(TABLET_GLASS), scale, fill=BOTTOM)

    mask = Image.new("L", (side, side), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, side - 1, side - 1),
                                           BACKGROUND_RADIUS * scale, fill=255)
    gradient.putalpha(mask)
    return gradient.resize((size, size), Image.LANCZOS)


def main():
    ASSETS.mkdir(exist_ok=True)
    (ASSETS / "icon.svg").write_text(svg(), encoding="utf-8", newline="\n")
    sizes = [16, 24, 32, 48, 64, 128, 256]
    images = [render(size) for size in sizes]
    images[-1].save(ASSETS / "icon.ico", sizes=[(s, s) for s in sizes],
                    append_images=images[:-1])
    print("Wrote", ASSETS / "icon.svg", "and", ASSETS / "icon.ico")


if __name__ == "__main__":
    main()
