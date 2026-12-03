"""Generate assets/app_icon.png (+ .ico) — no external assets needed."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "assets"
OUT.mkdir(exist_ok=True)
SIZE = 1024


def rounded(draw, box, radius, fill):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def build() -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))

    # soft drop shadow
    shadow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    rounded(sd, (60, 80, SIZE - 60, SIZE - 48), 210, (20, 24, 48, 90))
    shadow = shadow.filter(ImageFilter.GaussianBlur(30))
    img.alpha_composite(shadow)

    # indigo gradient tile
    grad = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(70, SIZE - 40):
        t = (y - 70) / (SIZE - 110)
        r = int(88 + (67 - 88) * t)
        g = int(82 + (48 - 82) * t)
        b = int(235 + (200 - 235) * t)
        gd.line([(0, y), (SIZE, y)], fill=(r, g, b, 255))
    mask = Image.new("L", (SIZE, SIZE), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle((70, 70, SIZE - 70, SIZE - 70), radius=200, fill=255)
    grad.putalpha(mask)
    img.alpha_composite(grad)

    # rising bars = progress
    d = ImageDraw.Draw(img)
    bar_color = (255, 255, 255, 235)
    bars = [(300, 620, 400, 780), (462, 520, 562, 780), (624, 400, 724, 780)]
    for x0, y0, x1, y1 in bars:
        d.rounded_rectangle((x0, y0, x1, y1), radius=26, fill=bar_color)

    # trend line with arrow head
    points = [(300, 560), (430, 470), (545, 505), (700, 330)]
    d.line(points, fill=(94, 234, 212, 255), width=34, joint="curve")
    ax, ay = points[-1]
    d.polygon([(ax + 46, ay - 52), (ax - 10, ay - 62), (ax + 26, ay + 4)], fill=(94, 234, 212, 255))

    return img


def main() -> None:
    img = build()
    png = OUT / "app_icon.png"
    img.save(png)
    img.resize((256, 256), Image.LANCZOS).save(OUT / "app_icon_256.png")
    img.save(
        OUT / "app_icon.ico",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print("wrote", png)


if __name__ == "__main__":
    main()
