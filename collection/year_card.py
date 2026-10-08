"""«Mi año en manga» shareable image (1080×1920, story format) generated with Pillow."""

import io

from PIL import Image, ImageDraw, ImageOps

from social.card import _fetch, _font

W, H = 1080, 1920
INK = (238, 234, 225)
MUTED = (169, 163, 153)
BG = (14, 14, 17)
ACCENT = (106, 154, 224)  # accent blue, readable on the dark card


def build_year_card(user, s: dict) -> bytes:
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    for x in range(0, W, 18):  # screentone fading down
        for y in range(0, 700, 18):
            shade = max(0, 34 - y // 30)
            d.ellipse([x, y, x + 2, y + 2], fill=(BG[0] + shade, BG[1] + shade, BG[2] + shade))

    d.rounded_rectangle([80, 90, 170, 180], radius=18, fill=ACCENT)
    d.text((125, 135), "棚", font=_font("YuGothB.ttc", 58), fill=(11, 18, 32), anchor="mm")
    d.text((200, 100), s.get("heading", "Mi año en manga"), font=_font("georgia.ttf", 40), fill=MUTED)
    d.text((200, 140), user.name[:24], font=_font("georgiab.ttf", 44), fill=INK)
    big = s.get("big_label", str(s["year"]))
    d.text((80, 260), big, font=_font("georgiab.ttf", 260 if len(big) <= 4 else 190), fill=ACCENT)

    rows = [
        (f"{s['added']}", "tomos nuevos en la estantería"),
        (f"{s['read']}", f"tomos leídos · unas {s['hours']} horas"),
        (f"{len(s['series_completed'])}", "series completadas"),
        (f"{len(s['series_started'])}", "series empezadas"),
    ]
    rows = [r for r in rows if r[0] != "0"]  # a big «0» is not something to share
    y = 640
    for value, label in rows:
        d.text((80, y), value, font=_font("georgiab.ttf", 110), fill=INK)
        d.text((80 + 40 + d.textlength(value, font=_font("georgiab.ttf", 110)), y + 52), label, font=_font("georgia.ttf", 38), fill=MUTED)
        y += 150

    facts = []
    if s["top_author"]:
        facts.append(("Mangaka del año", s["top_author"][0]))
    if s["top_read"]:
        facts.append(("Serie más leída", s["top_read"][0].series.title))
    if s.get("top_month"):
        facts.append(("Mes más comprador", s["top_month"][0].capitalize()))
    if s["favorite"]:
        facts.append(("Tu favorita", f"{s['favorite'].series.title} · {s['favorite'].rating}/5"))
    y += 30
    for label, value in facts[:4]:
        d.text((80, y), label.upper(), font=_font("georgia.ttf", 28), fill=ACCENT)
        d.text((80, y + 38), value[:34], font=_font("georgiab.ttf", 46), fill=INK)
        y += 120

    # Covers of the series completed (or most read) this year along the bottom.
    picks = [e.series for e in s["series_completed"] if e.series.cover_url][:4]
    if not picks and s["top_read"] and s["top_read"][0].series.cover_url:
        picks = [s["top_read"][0].series]
    x = 80
    for series in picks[:4]:
        cover = _fetch(series.cover_url) if series.cover_url else None
        if cover:
            im.paste(ImageOps.fit(cover, (210, 294)), (x, H - 400))
            x += 235
    d.text((W / 2, H - 60), "MangaShelf · tu colección de manga, tomo a tomo", font=_font("georgia.ttf", 30), fill=MUTED, anchor="mm")

    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()
