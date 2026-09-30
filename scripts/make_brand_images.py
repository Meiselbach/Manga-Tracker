"""Generate the app icons and the social preview image (static/img). Run once after changing the brand:

    .venv/Scripts/python scripts/make_brand_images.py
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "static" / "img"
VERMILION = (210, 60, 36)
PAPER = (255, 250, 243)
INK = (29, 27, 23)
KANJI_FONT = "C:/Windows/Fonts/YuGothB.ttc"
TEXT_FONT = "C:/Windows/Fonts/georgiab.ttf"


def font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default(size)


def icon(size: int, maskable: bool = False) -> Image.Image:
    im = Image.new("RGB", (size, size), VERMILION)
    d = ImageDraw.Draw(im)
    if not maskable:
        im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([0, 0, size - 1, size - 1], radius=size // 5, fill=VERMILION)
    f = font(KANJI_FONT, int(size * (0.5 if maskable else 0.62)))
    d.text((size / 2, size / 2), "棚", font=f, fill=PAPER, anchor="mm")
    return im


def og_image() -> Image.Image:
    w, h = 1200, 630
    im = Image.new("RGB", (w, h), (243, 239, 230))
    d = ImageDraw.Draw(im)
    for x in range(0, w, 14):  # screentone dots
        for y in range(0, h, 14):
            d.ellipse([x, y, x + 2, y + 2], fill=(226, 219, 205))
    im.paste(icon(180), (90, 90), icon(180))
    d.text((90, 320), "MangaShelf", font=font(TEXT_FONT, 104), fill=INK)
    d.text((94, 450), "Tu colección de manga, tomo a tomo.", font=font(TEXT_FONT, 38), fill=VERMILION)
    # a little shelf of spines on the right
    colors = [(140, 58, 45), (140, 58, 45), (140, 58, 45), None, (60, 96, 150), (60, 96, 150), (70, 130, 90), (160, 120, 50)]
    x = 900
    for i, c in enumerate(colors):
        top = 170 + (i % 3) * 18
        if c:
            d.rounded_rectangle([x, top, x + 30, 520], radius=5, fill=c)
        else:
            d.rounded_rectangle([x, top, x + 30, 520], radius=5, outline=VERMILION, width=4)
        x += 35
    d.rounded_rectangle([885, 520, 1190, 540], radius=6, fill=(207, 197, 178))
    return im


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    icon(192).save(OUT / "icon-192.png")
    icon(512).save(OUT / "icon-512.png")
    icon(512, maskable=True).save(OUT / "icon-maskable-512.png")
    og_image().save(OUT / "og.png", optimize=True)
    print("OK:", ", ".join(p.name for p in OUT.iterdir()))
