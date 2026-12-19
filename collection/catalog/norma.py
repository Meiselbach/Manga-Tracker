"""Norma Editorial: paginated catalogue pages (50 volumes each) plus one page per volume whose
JSON-LD `Book` has ISBN, author, release date, price and a big cover. Buying goes through the
official Norma Comics link by ISBN."""

import html
import json
import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from .base import Http, Product, Source, isbn13, split_title, tidy_title

log = logging.getLogger(__name__)

ITEM_RE = re.compile(
    r'<a href="(?P<url>/ficha/manga/(?P<series>[^/"]+)/(?P<slug>[^"]+))">.*?data-src="(?P<img>[^"]+)".*?<h2>(?P<title>[^<]+)</h2>',
    re.S,
)
LAST_PAGE_RE = re.compile(r"\?p=(\d+)")
CATALAN_RE = re.compile(r"\s*\(\s*(?:ed\.?\s*)?catal[aà]\s*\)|\s*ed\.?\s*catal[aà]", re.I)
NOT_A_PERSON_RE = re.compile(r"™|®|\binc\b|\bltd\b|studio|estudio", re.I)


class NormaEditorial(Source):
    key = "norma"
    name = "Norma Editorial"
    publisher = "Norma Editorial"
    website = "https://www.normaeditorial.com"
    listing = "/catalogo/manga"
    delay = 1.5

    def products(self, http: Http, limit: int | None = None):
        first = http.get(f"{self.website}{self.listing}")
        pages = max([int(n) for n in LAST_PAGE_RE.findall(first)] + [1])
        items = self.parse_listing(first)
        for page in range(2, pages + 1):
            if limit and len(items) >= limit:
                break
            items += self.parse_listing(http.get(f"{self.website}{self.listing}?p={page}"))
        items = list({i["url"]: i for i in items}.values())[:limit]
        log.info("Norma: %s tomos en %s páginas", len(items), pages)

        known = self.known_volumes()
        products = []
        for n, item in enumerate(items, 1):
            cached = known.get(item["url"])
            details = {} if cached else self.details(http, item["url"])
            if n % 200 == 0:
                log.info("Norma: %s/%s fichas", n, len(items))
            products.append(self.to_product(item, details, cached))
        self.editions_as_series(items, products)
        return products

    @staticmethod
    def editions_as_series(items, products):
        """Norma files «Edición coleccionista», «Kanzenban»… as their own series (own URL slug).
        If every volume under a slug shares the same edition, it's part of the series name."""
        by_slug = {}
        for item, p in zip(items, products, strict=False):
            by_slug.setdefault(item["series"], []).append(p)
        for group in by_slug.values():
            variants = {p.variant for p in group}
            if len(variants) == 1 and (variant := variants.pop()):
                for p in group:
                    p.series_title = f"{p.series_title} ({variant[0].upper()}{variant[1:]})"
                    p.variant = ""

    @staticmethod
    def parse_listing(page_html: str):
        return [m.groupdict() for m in ITEM_RE.finditer(page_html)]

    def details(self, http: Http, path: str) -> dict:
        try:
            page_html = http.get(f"{self.website}{path}")
        except Exception as exc:  # one broken page must not stop a 3,000-page import
            log.warning("Norma: no puedo leer %s (%s)", path, exc)
            return {}
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page_html, re.S):
            try:
                data = json.loads(block)
            except ValueError:
                continue
            if data.get("@type") == "Book":
                return data
        return {}

    def to_product(self, item, details, cached) -> Product:
        raw_title = html.unescape(item["title"]).strip()
        catalan = "catala" in item["series"] or bool(CATALAN_RE.search(raw_title))
        title = tidy_title(CATALAN_RE.sub("", raw_title))
        series, number, variant = split_title(title, trailing_number=True)
        if catalan:
            series += " (Ed. Català)"
        cover = details.get("image") or details.get("thumbnailUrl") or ""
        if not cover:
            cover = f"{self.website}{item['img']}".replace("_medium.", "_big.")
        isbn = isbn13(details.get("isbn")) if details else (cached.isbn if cached else "")
        price = None
        if details.get("offers", {}).get("price"):
            try:
                price = Decimal(str(details["offers"]["price"]))
            except InvalidOperation:
                price = None
        elif cached:
            price = cached.price
        released = None
        if details.get("datePublished"):
            try:
                released = date.fromisoformat(details["datePublished"][:10])
            except ValueError:
                released = None
        elif cached:
            released = cached.release_date
        authors = [
            a.strip()
            for a in re.split(r",| y |/|\|", details.get("author") or "")
            if a.strip() and not NOT_A_PERSON_RE.search(a)
        ]
        return Product(
            source_id=item["url"],
            title=title,
            series_title=series,
            number=number or 1,
            variant=variant,
            isbn=isbn,
            price=price,
            cover_url=cover if cover.startswith("http") else f"{self.website}{cover}",
            shop_url=f"https://www.normacomics.com/redirect-by-isbn?q={isbn}" if isbn else f"{self.website}{item['url']}",
            series_url=f"{self.website}/catalogo/manga/serie/{item['series']}",
            release_date=released,
            authors=authors,
            single_volume=number is None,
            aliases=[item["series"].replace("-", " ")],
            language="ca" if catalan else "es",
        )
