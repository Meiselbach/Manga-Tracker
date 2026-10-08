"""Shopify storefronts publish their catalogue at /products.json — one request per 250 products."""

import html
import logging
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from .base import Http, Product, Source, choose_covers, isbn13, norm, split_title

DEMOGRAPHICS = {"seinen": "Seinen", "shonen": "Shonen", "shojo": "Shojo", "josei": "Josei", "kodomo": "Kodomo"}
GENERIC_TAGS = {"bl", "yaoi", "yuri", "gl", "tomos unicos", "novedades", "preventa", "manga", "manhwa", "novela"}
SINGLE_TAGS = {"tomos unicos", "tomo unico"}

log = logging.getLogger(__name__)


class ShopifySource(Source):
    page_size = 250

    def raw_products(self, http: Http, limit: int | None = None):
        page = 1
        count = 0
        while True:
            batch = http.json(f"{self.website.rstrip('/')}/products.json?limit={self.page_size}&page={page}")["products"]
            for item in batch:
                yield item
                count += 1
                if limit and count >= limit:
                    return
            if len(batch) < self.page_size:
                return
            page += 1

    date_field = "published_at"  # which Shopify timestamp best approximates the release date
    author_re = None  # regex over a product page that captures the author block, if the theme shows one

    def products(self, http: Http, limit: int | None = None):
        raw = list(self.raw_products(http, limit))
        parsed = []
        for item in raw:
            if p := self.to_product(item):
                parsed.append((item, p))
        self.assign_authors(parsed)
        if self.author_re:
            self.authors_from_pages(http, parsed)
        products = [p for _, p in parsed]
        choose_covers(http, products)
        return products

    def authors_from_pages(self, http: Http, parsed):
        """The bulk JSON has no author field; the product page does. One page per series is enough,
        and series that already have an author in the database are skipped."""
        from ..models import Series

        known = {
            norm(title)
            for title in Series.objects.filter(publisher__name__iexact=self.publisher)
            .exclude(author="")
            .values_list("title", flat=True)
        }
        groups = defaultdict(list)
        for _, p in parsed:
            groups[norm(p.series_title)].append(p)
        for key, items in groups.items():
            if key in known:
                continue
            first = min(items, key=lambda p: p.number)
            try:
                page = http.get(first.shop_url)
            except Exception as exc:  # a missing page must not stop the import
                log.warning("%s: no puedo leer %s (%s)", self.name, first.shop_url, exc)
                continue
            block = self.author_re.search(page)
            names = [html.unescape(n).strip() for n in re.findall(r"<h3>([^<]+)</h3>", block.group(0))] if block else []
            names = [n for part in names for n in re.split(r",| y |/", part) if n.strip()]
            if not names:
                continue
            for p in items:
                p.authors = [n.strip() for n in names]
                p.aliases = [a for a in p.aliases if norm(a) not in {norm(n) for n in names}]

    def to_product(self, item) -> Product | None:
        variant = item["variants"][0] if item.get("variants") else {}
        tags = [t.strip() for t in item.get("tags", []) if t.strip()]
        tag_keys = {norm(t) for t in tags}
        series, number, edition = split_title(item["title"], trailing_number=False)
        single = bool(tag_keys & SINGLE_TAGS) or number is None
        try:
            price = Decimal(str(variant.get("price"))) if variant.get("price") else None
        except InvalidOperation:
            price = None
        published = (item.get(self.date_field) or item.get("published_at") or "")[:10]
        images = item.get("images") or []
        return Product(
            source_id=str(item["id"]),
            title=item["title"],
            series_title=series,
            number=number or 1,
            variant=edition,
            isbn=isbn13(variant.get("sku")) or isbn13(variant.get("barcode")),
            price=price,
            cover_url=images[0]["src"] if images else "",
            gallery=[img["src"] for img in images],
            shop_url=f"{self.website.rstrip('/')}/products/{item['handle']}",
            release_date=date.fromisoformat(published) if published else None,
            demographic=next((DEMOGRAPHICS[k] for k in tag_keys if k in DEMOGRAPHICS), ""),
            single_volume=single,
            available=variant["available"] if isinstance(variant.get("available"), bool) else None,
        )

    def assign_authors(self, parsed):
        """Shopify tags mix authors, original titles and genres. A tag shared by several different
        series is almost always a person (the mangaka); tags unique to one series are usually its
        original title."""
        series_by_tag = defaultdict(set)
        for item, p in parsed:
            for t in item.get("tags", []):
                series_by_tag[t.strip()].add(norm(p.series_title))
        for item, p in parsed:
            own = norm(p.series_title)
            authors, others = [], []
            for t in (t.strip() for t in item.get("tags", [])):
                k = norm(t)
                if not t or k in DEMOGRAPHICS or k in GENERIC_TAGS or k == own:
                    continue
                (authors if len(series_by_tag[t]) >= 2 else others).append(t)
            p.authors = authors
            p.aliases = others


class MilkyWay(ShopifySource):
    key = "milkyway"
    name = "Milky Way Ediciones"
    publisher = "Milky Way"
    website = "https://www.milkywayediciones.com"
    delay = 1.0
    # `published_at` was reset for ~120 products when the shop opened (May 2016); `created_at`
    # follows each volume's announcement closely, so it is the better release-date estimate.
    date_field = "created_at"
    author_re = re.compile(r'<div class="product-main__author">.*?</div>', re.S)


