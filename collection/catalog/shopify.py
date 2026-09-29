"""Shopify storefronts publish their catalogue at /products.json — one request per 250 products."""

from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from .base import Http, Product, Source, isbn13, norm, split_title

DEMOGRAPHICS = {"seinen": "Seinen", "shonen": "Shonen", "shojo": "Shojo", "josei": "Josei", "kodomo": "Kodomo"}
GENERIC_TAGS = {"bl", "yaoi", "yuri", "gl", "tomos unicos", "novedades", "preventa", "manga", "manhwa", "novela"}
SINGLE_TAGS = {"tomos unicos", "tomo unico"}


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

    def products(self, http: Http, limit: int | None = None):
        raw = list(self.raw_products(http, limit))
        parsed = []
        for item in raw:
            if p := self.to_product(item):
                parsed.append((item, p))
        self.assign_authors(parsed)
        return [p for _, p in parsed]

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
        published = (item.get("published_at") or "")[:10]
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
            shop_url=f"{self.website.rstrip('/')}/products/{item['handle']}",
            release_date=date.fromisoformat(published) if published else None,
            demographic=next((DEMOGRAPHICS[k] for k in tag_keys if k in DEMOGRAPHICS), ""),
            single_volume=single,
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


