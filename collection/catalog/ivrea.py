"""Editorial Ivrea (Spain): one WordPress page per series with author, original title, demographic,
status («COMPLETA (20 TOMOS)») and a gallery with every volume's cover. No ISBN or price; buying
goes through the series page («¿Dónde conseguir este título?»)."""

import html
import logging
import re

from .base import Http, Product, Source, tidy_title

log = logging.getLogger(__name__)

SERIES_LINK_RE = re.compile(r'href="(https://www\.editorialivrea\.com/ESP/titulo/([^"/]+)/)"')
GALLERY_RE = re.compile(r'(https://[^"\s]+/photo-gallery/[^"\s/]+/[^"\s/]*?(\d{1,3})\.(?:jpe?g|png|webp))', re.I)
TOTAL_RE = re.compile(r"\((\d{1,3}) TOMOS?\)", re.I)


def page_text(raw: str) -> str:
    body = raw[raw.find("<body") :]
    body = re.sub(r"<script.*?</script>|<style.*?</style>", " ", body, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", " | ", body))
    return re.sub(r"(\|\s*)+", "| ", re.sub(r"\s+", " ", text))


def field(text: str, label: str) -> str:
    m = re.search(rf"{label}\s*:?\s*\|\s*([^|]+)", text, re.I)
    return m.group(1).strip() if m else ""


class Ivrea(Source):
    key = "ivrea"
    name = "Editorial Ivrea"
    publisher = "Ivrea"
    website = "https://www.editorialivrea.com/ESP/"
    delay = 3.0  # their server struggles under load

    def products(self, http: Http, limit: int | None = None):
        catalog = http.get(f"{self.website}catalogo/")
        series_pages = list(dict.fromkeys(url for url, _ in SERIES_LINK_RE.findall(catalog)))
        log.info("Ivrea: %s series", len(series_pages))
        products = []
        for n, url in enumerate(series_pages, 1):
            if limit and len(products) >= limit:
                break
            try:
                raw = http.get(url)
            except Exception as exc:
                log.warning("Ivrea: no puedo leer %s (%s)", url, exc)
                continue
            products += self.parse_series(url, raw)
            if n % 50 == 0:
                log.info("Ivrea: %s/%s series", n, len(series_pages))
        return products[:limit] if limit else products

    def parse_series(self, url: str, raw: str) -> list[Product]:
        text = page_text(raw)
        genre = field(text, r"Genre\(s\)")
        if "novela" in genre.lower():
            return []  # light novels are books, not manga volumes
        m_title = re.search(r"<title>([^<]+)</title>", raw) or re.search(
            r'<meta property="og:title" content="([^"]+)"', raw
        )
        title = html.unescape(m_title.group(1)).strip() if m_title else url.rstrip("/").rsplit("/", 1)[-1]
        title = tidy_title(re.sub(r"\s*[–—|-]\s*(Editorial )?Ivrea.*$", "", title, flags=re.I))
        authors = [a.strip().title() for a in re.split(r",|/| y ", field(text, "AUTOR")) if a.strip()]
        if not authors:
            authors = [a.strip() for a in re.split(r",|/", field(text, r"Author\(s\)")) if a.strip()]
        status = field(text, "ESTADO")
        m_total = TOTAL_RE.search(status)
        single = "ÚNICO" in status.upper() or "UNICO" in status.upper()
        demographic = field(text, "DEMOGRAFÍA").capitalize()
        original = field(text, "NOMBRE ORIGINAL JAPON[ÉE]S") or field(text, "NOMBRE ORIGINAL")

        covers = {}
        for img, num in GALLERY_RE.findall(raw):
            covers.setdefault(int(num), img)
        if not covers:
            m_img = re.search(r'<meta property="og:image" content="([^"]+)"', raw) or re.search(
                r'src="(https://www\.editorialivrea\.com/ESP/wp-content/uploads/(?!.*logo)[^"]+\.(?:jpe?g|png|webp))"', raw, re.I
            )
            covers = {1: m_img.group(1)} if m_img else {1: ""}
            single = single or not m_total

        common = dict(
            series_title=title,
            shop_url=url,
            series_url=url,
            authors=authors[:4],
            original_title=original.title() if original.isupper() else original,
            demographic=demographic,
            total=int(m_total.group(1)) if m_total else None,
            aliases=[url.rstrip("/").rsplit("/", 1)[-1].replace("-", " "), original],
        )
        return [
            Product(
                source_id=f"{url}#{number}",
                title=title if single else f"{title} {number}",
                number=number,
                cover_url=cover,
                single_volume=single,
                **common,
            )
            for number, cover in sorted(covers.items())
            if number > 0
        ]
