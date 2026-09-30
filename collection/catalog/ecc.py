"""ECC Ediciones: the «Manga» section lists series; each series page lists its volumes with title,
authors, format with release date («Disponible el 08/05/2018»), price and a cover."""

import html
import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from .base import Http, Product, Source, isbn13, split_title, tidy_title

log = logging.getLogger(__name__)

SERIES_RE = re.compile(r"comics/([a-z0-9-]+-\d+)\.html")
ITEM_RE = re.compile(r'<li>\s*<div class="imgprod">(?P<block>.*?)<div class="raya"></div>', re.S)
NOT_MANGA = {"dc-young-adult-5080", "batman-y-la-liga-de-la-justicia-3845"}


class ECC(Source):
    key = "ecc"
    name = "ECC Ediciones"
    publisher = "ECC"
    website = "https://www.ecceditorial.com"
    delay = 2.0

    def products(self, http: Http, limit: int | None = None):
        home = http.get(f"{self.website}/")
        manga = http.get(f"{self.website}/comics/manga-1351.html")
        # The manga page's series links, minus the site-wide navigation that every page has.
        series = sorted(set(SERIES_RE.findall(manga)) - set(SERIES_RE.findall(home)) - NOT_MANGA)
        log.info("ECC: %s series de manga", len(series))
        products = []
        for slug in series:
            if limit and len(products) >= limit:
                break
            url = f"{self.website}/comics/{slug}.html"
            try:
                first = http.get(url)
                pages = [first]
                last = max([int(n) for n in re.findall(rf"{re.escape(slug)}_p-(\d+)\.html", first)] + [1])
                for n in range(2, last + 1):
                    pages.append(http.get(f"{self.website}/comics/{slug}_p-{n}.html"))
                for page in pages:
                    products += self.parse_series(url, page)
            except Exception as exc:
                log.warning("ECC: no puedo leer %s (%s)", url, exc)
        products = products[:limit] if limit else products
        self.add_details(http, products)
        return products

    def add_details(self, http: Http, products: list[Product]) -> None:
        """The ISBN (and sometimes a bigger cover) is only on each volume's page. Volumes imported
        before with an ISBN reuse it instead of fetching the page again."""
        known = self.known_volumes()
        for n, p in enumerate(products, 1):
            cached = known.get(p.source_id)
            if cached and (cached.cover_url or p.cover_url):  # no image yet → read the page again
                p.isbn = cached.isbn
                # Keep a sharper cover found elsewhere (fill_covers, which verifies the image) instead
                # of ECC's small one.
                if cached.cover_url.startswith(("https://www.normacomics.com/", "https://covers.openlibrary.org/")) or not p.cover_url:
                    p.cover_url = cached.cover_url
                continue
            try:
                page = http.get(p.shop_url)
            except Exception as exc:
                log.warning("ECC: no puedo leer %s (%s)", p.shop_url, exc)
                continue
            text = html.unescape(re.sub(r"<[^>]+>", " ", page))
            if m := re.search(r"ISBN:?\s*([0-9Xx][0-9Xx\-\s]{12,20})", text):
                p.isbn = isbn13(m.group(1))
            product_id = p.source_id.rsplit("-", 1)[-1]
            images = re.findall(rf"(content/productos/{product_id}/[^\"'\s>]+\.(?:jpe?g|png|gif|webp))", page, re.I)
            if images:
                # Prefer the largest rendition the page offers (…_WEB_156 over …_WEB_76).
                best = max(images, key=lambda u: int(m.group(1)) if (m := re.search(r"_(\d+)\.\w+$", u)) else 999)
                p.cover_url = f"{self.website}/{best}"
            if n % 100 == 0:
                log.info("ECC: %s/%s fichas", n, len(products))

    def parse_series(self, url: str, raw: str) -> list[Product]:
        products = []
        for m in ITEM_RE.finditer(raw):
            block = m.group("block")
            link = re.search(r'href="\.\./comic/([^"]+)\.html"', block)
            name = re.search(r'class="titprod"><a[^>]*>([^<]+)</a>', block)
            if not (link and name):
                continue
            title = tidy_title(html.unescape(name.group(1)).strip())
            series, number, variant = split_title(title, trailing_number=True)
            total = None
            if of := re.fullmatch(r"de (\d{1,3})", variant):  # «núm. 01 de 10»
                total, variant = int(of.group(1)), ""
            info = html.unescape(re.sub(r"<[^>]+>", " ", block))
            authors = []
            for label in ("GUIÓN", "DIBUJO"):
                if a := re.search(rf"{label}:\s*([^\n]+?)\s{{2,}}|{label}:\s*(.+?)(?=GUIÓN|DIBUJO|FORMATO|$)", info):
                    authors += [x.strip() for x in re.split(r",| y ", a.group(1) or a.group(2)) if x.strip()]
            released = None
            if d := re.search(r"Disponible el (\d{2})/(\d{2})/(\d{4})", info):
                released = date(int(d.group(3)), int(d.group(2)), int(d.group(1)))
            price = None
            if p := re.search(r'class="precio">\s*([\d.,]+)', block):
                try:
                    price = Decimal(p.group(1).replace(".", "").replace(",", "."))
                except InvalidOperation:
                    price = None
            # Use the image exactly as listed: larger renditions (_WEB_156) don't exist for every volume.
            img = re.search(r"(content/productos/[^\"'\s>]+\.(?:jpe?g|png|gif|webp))", block, re.I)
            cover = f"{self.website}/{img.group(1)}" if img else ""
            products.append(
                Product(
                    source_id=link.group(1),
                    title=title,
                    series_title=series,
                    number=number or 1,
                    variant=variant,
                    price=price,
                    cover_url=cover,
                    shop_url=f"{self.website}/comic/{link.group(1)}.html",
                    series_url=url,
                    release_date=released,
                    authors=list(dict.fromkeys(authors))[:4],
                    single_volume=number is None,
                    total=total,
                )
            )
        return products
