"""Shareable «mi estantería» image (1080×1350, Instagram portrait) generated with Pillow."""

import io
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageDraw, ImageFont, ImageOps

from collection.catalog.base import USER_AGENT
from collection.stats import collection_stats, summarize, user_collection

W, H = 1080, 1350
PAPER = (243, 239, 230)
INK = (29, 27, 23)
MUTED = (120, 112, 100)
ACCENT = (43, 79, 138)  # accent blue
FONTS = Path("C:/Windows/Fonts")  # used locally; in production Pillow's default font is the fallback


def _font(name, size):
    for candidate in (FONTS / name, Path(settings.BASE_DIR) / "static" / "fonts" / name):
        try:
            return ImageFont.truetype(str(candidate), size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _fetch(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=4) as resp:
            return Image.open(io.BytesIO(resp.read())).convert("RGB")
    except Exception:
        return None


def _fallback_cover(series, size):
    """Same idea as the web: a coloured cover with the title when there is no image."""
    import colorsys

    r, g, b = (int(c * 255) for c in colorsys.hls_to_rgb(series.hue / 360, 0.35, 0.45))
    im = Image.new("RGB", size, (r, g, b))
    d = ImageDraw.Draw(im)
    d.text((14, size[1] - 20), series.title[:28], font=_font("georgiab.ttf", 22), fill=(255, 250, 243), anchor="ls")
    return im


def build_card(owner, show_prices: bool) -> bytes:
    entries = list(user_collection(owner))
    summaries = [summarize(e) for e in entries]
    stats = collection_stats(summaries)
    # Real covers first, then complete series, then the biggest ones. 3×2 grid.
    featured = sorted(summaries, key=lambda s: (bool(s.series.cover_url), s.is_complete, s.owned_count), reverse=True)[:6]

    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)
    for x in range(0, W, 16):  # screentone
        for y in range(0, 260, 16):
            d.ellipse([x, y, x + 2, y + 2], fill=(228, 221, 207))

    # header
    d.rounded_rectangle([60, 60, 150, 150], radius=18, fill=ACCENT)
    d.text((105, 105), "棚", font=_font("YuGothB.ttc", 58), fill=(255, 250, 243), anchor="mm")
    d.text((175, 78), "La estantería de", font=_font("georgia.ttf", 34), fill=MUTED)
    d.text((175, 118), owner.name[:26], font=_font("georgiab.ttf", 56), fill=INK)

    # 3×2 covers
    cw, ch, gap, top = 290, 406, 30, 230
    left = (W - (cw * 3 + gap * 2)) // 2
    urls = [s.series.cover_url for s in featured]
    with ThreadPoolExecutor(max_workers=6) as pool:
        images = list(pool.map(lambda u: _fetch(u) if u else None, urls))
    for i, (s, cover) in enumerate(zip(featured, images, strict=True)):
        x = left + (i % 3) * (cw + gap)
        y = top + (i // 3) * (ch + gap) if i < 9 else 0
        if y + ch > H - 230:
            break
        tile = ImageOps.fit(cover, (cw, ch)) if cover else _fallback_cover(s.series, (cw, ch))
        shadow = Image.new("RGB", (cw, ch), (205, 196, 180))
        im.paste(shadow, (x + 6, y + 8))
        im.paste(tile, (x, y))
        if s.is_complete:  # the 完 seal
            d.rounded_rectangle([x + cw - 76, y + 14, x + cw - 14, y + 76], radius=10, fill=(255, 250, 243), outline=ACCENT, width=4)
            d.text((x + cw - 45, y + 45), "完", font=_font("YuGothB.ttc", 38), fill=ACCENT, anchor="mm")

    # stats footer
    y = H - 200
    d.line([60, y, W - 60, y], fill=(214, 205, 189), width=2)
    figures = [
        (f"{stats.volumes_owned}", "tomos"),
        (f"{stats.series_count}", "series"),
        (f"{stats.by_status.get('completed', 0)}", "completadas"),
        (f"{stats.read_pct}%", "leído") if not show_prices else (f"{int(stats.total_value)} €", "invertidos"),
    ]
    col = (W - 120) / len(figures)
    for i, (value, label) in enumerate(figures):
        cx = 60 + col * i + col / 2
        d.text((cx, y + 62), value, font=_font("georgiab.ttf", 58), fill=INK, anchor="mm")
        d.text((cx, y + 115), label, font=_font("georgia.ttf", 28), fill=MUTED, anchor="mm")
    site = settings.SITE_URL.replace("https://", "").replace("http://", "")
    d.text((W / 2, H - 38), f"MangaShelf · {site}/u/{owner.username}", font=_font("georgia.ttf", 26), fill=ACCENT, anchor="mm")

    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()
