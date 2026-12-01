"""Regenerate assets/app.png and assets/app.ico (needs Pillow)."""
import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "assets"
S = 1024  # draw large, downsample for smooth edges


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def draw() -> Image.Image:
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([40, 40, S - 40, S - 40], radius=210, fill=(16, 22, 30, 255), outline=(40, 52, 66, 255), width=14)
    cx, cy, r, w = S / 2, S * 0.64, S * 0.36, 104
    red, amber, green = (240, 82, 79), (242, 169, 59), (34, 192, 122)
    steps = 180
    for i in range(steps):  # gauge arc: red -> amber -> green
        t = i / (steps - 1)
        col = lerp(red, amber, t / 0.5) if t < 0.5 else lerp(amber, green, (t - 0.5) / 0.5)
        a0 = 180 + 180 * i / steps
        d.arc([cx - r, cy - r, cx + r, cy + r], a0, a0 + 180 / steps + 0.8, fill=col, width=w)
    ang = math.radians(180 + 180 * 0.82)  # needle pointing into the green zone
    nx, ny = cx + (r - 40) * math.cos(ang), cy + (r - 40) * math.sin(ang)
    d.line([cx, cy, nx, ny], fill=(232, 238, 245), width=46)
    d.ellipse([cx - 58, cy - 58, cx + 58, cy + 58], fill=(65, 184, 255))
    d.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], fill=(16, 22, 30))
    return im


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    big = draw()
    big.resize((512, 512), Image.LANCZOS).save(OUT / "app.png")
    big.resize((256, 256), Image.LANCZOS).save(OUT / "app.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote", OUT / "app.png", OUT / "app.ico")
