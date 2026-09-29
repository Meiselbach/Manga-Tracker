"""PrestaShop 1.7+ stores answer category listings as JSON when asked with an XMLHttpRequest header.
Each product page embeds the product itself as JSON (`data-product`): features such as «Autores»,
the series category and the exact price. The ISBN, when published, is in the description."""

import html
import json
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from .base import Http, Product, Source, choose_covers, isbn13, norm, split_title, tidy_title

SKIP_RE = re.compile(r"\b(pack|lote|camiseta|tote|totebag|bolsa|marcap[aá]ginas|p[oó]ster|l[aá]mina|merch)\b", re.I)
ISBN_RE = re.compile(r"ISBN\s*:?\s*([0-9Xx][0-9Xx\-\s]{12,20})")
NUMBER_WORDS = {
    "un": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
    "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
}
TOTAL_RE = re.compile(r"serie (?:cerrada )?de (\d{1,3}|[a-zá-ú]+) (?:tomos|vol[uú]menes)", re.I)
GENERIC_CATEGORIES = {"", "inicio", "colecciones", "tienda", "novedades"}


def original_image(url: str) -> str:
    """PrestaShop resizes covers onto padded square canvases («418-thickbox_default/…»); the
    uploaded original lives at /img/p/4/1/8/418.jpg and fills the whole cover."""
    m = re.match(r"(https?://[^/]+)/(\d+)-[a-z_]+/", url or "")
    if not m:
        return url or ""
    image_id = m.group(2)
    return f"{m.group(1)}/img/p/{'/'.join(image_id)}/{image_id}.jpg"


def added_on(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value and not str(value).startswith("0000") else None
    except ValueError:
        return None


def embedded_product(raw_html: str) -> dict:
    m = re.search(r'data-product="([^"]+)"', raw_html)
    return json.loads(html.unescape(m.group(1))) if m else {}


TEXT_AUTHORS_RE = re.compile(
    r"Autor(?:es|a|as)?\s*:\s*(.+?)(?=\s+(?:Sinopsis|Serie|Tomo|Páginas|ISBN|Precio|Esta|Este|La|El|Los|Las|Un|Una)\b|[.\"“«]|$)",
    re.I,
)


def text_authors(text: str) -> str:
    """«Autor : NOKUTO KOIKE Serie cerrada de tres volúmenes…» → «NOKUTO KOIKE»."""
    m = TEXT_AUTHORS_RE.search(text)
    return m.group(1).strip(" ,;") if m and len(m.group(1)) <= 80 else ""


def person_name(name: str) -> str:
    name = " ".join(name.split()).strip(" ,;.")
    return name.title() if name.isupper() and len(name) > 3 else name


def share_category_authors(products):
    """Kibook files products in per-author/per-series categories. A volume whose page names no
    author takes the author of the other products in its (non-generic) category."""
    by_category = defaultdict(list)
    for p in products:
        cat = p.aliases[0] if p.aliases else ""
        if cat and cat not in GENERIC_CATEGORIES:
            by_category[cat].append(p)
    for items in by_category.values():
        known = list(dict.fromkeys(a for p in items for a in p.authors))
        if known:
            for p in items:
                if not p.authors:
                    p.authors = known[:4]


def announced_total(text: str) -> int | None:
    m = TOTAL_RE.search(text)
    if not m:
        return None
    word = m.group(1).lower()
    return int(word) if word.isdigit() else NUMBER_WORDS.get(word)


class PrestaShopSource(Source):
    listing_path = ""  # category that lists every product, e.g. "/4-tienda"
    trailing_numbers = False  # also read «Los últimos doctores 2» as volume 2

    def products(self, http: Http, limit: int | None = None):
        items, page = [], 1
        while True:
            data = http.json(
                f"{self.website.rstrip('/')}{self.listing_path}?page={page}",
                headers={"X-Requested-With": "XMLHttpRequest"},
            )
            items.extend(data.get("products", []))
            if page >= int(data.get("pagination", {}).get("pages_count") or 1) or (limit and len(items) >= limit):
                break
            page += 1
        items = [i for i in items if not SKIP_RE.search(i.get("name", ""))][:limit]

        result = []
        for item in items:
            data = embedded_product(http.get(item["url"])) or item
            features = {f["name"].lower(): f["value"] for f in data.get("features", [])}
            text = " ".join(
                re.sub(r"<[^>]+>", " ", html.unescape(data.get(k) or "")) for k in ("description_short", "description")
            )
            name = tidy_title(html.unescape(data.get("name") or item["name"]))
            series, number, variant = split_title(name, trailing_number=self.trailing_numbers)
            m_isbn = ISBN_RE.search(text) or ISBN_RE.search(" ".join(features.values()))
            authors = features.get("autores") or features.get("autor") or text_authors(text)
            cover = original_image(((item.get("cover") or {}).get("large") or {}).get("url", ""))
            result.append(
                Product(
                    source_id=str(item["id_product"]),
                    title=name,
                    series_title=series,
                    number=number or 1,
                    variant=variant,
                    isbn=isbn13(m_isbn.group(1)) if m_isbn else "",
                    price=Decimal(str(data.get("price_amount"))).quantize(Decimal("0.01"))
                    if data.get("price_amount") is not None
                    else None,
                    cover_url=cover,
                    shop_url=item["url"],
                    authors=[person_name(a) for a in re.split(r",| y |&", authors) if a.strip()][:4],
                    single_volume=number is None,
                    total=announced_total(text),
                    # When the volume was added to the shop: close to its release.
                    release_date=added_on(data.get("date_add")),
                    aliases=[data.get("category") or ""],
                    gallery=[
                        original_image((img.get("bySize", {}).get("large_default") or {}).get("url", ""))
                        for img in data.get("images", [])
                    ],
                )
            )
        share_category_authors(result)
        choose_covers(http, result)
        for p in result:
            # Categories are sometimes per author, so only trust one that looks like the title.
            cats = [norm(a.replace("-", " ")) for a in p.aliases if a not in GENERIC_CATEGORIES]
            p.aliases = [c for c in cats if c and (norm(p.series_title).startswith(c) or c.startswith(norm(p.series_title)))]
        merge_prefixed_series(result)
        return result


def merge_prefixed_series(products):
    """«Distant Sky» vol. 1 and «Distant Sky: El cielo del abismo» vols. 2–6 are one series: when a
    numbered series' title is the start of another numbered series' title and their volume numbers
    don't collide, fold the short one into the long one. One-shots are never merged."""
    by_series = defaultdict(list)
    for p in products:
        if not p.single_volume:
            by_series[norm(p.series_title)].append(p)
    keys = sorted(by_series, key=len)
    for i, short in enumerate(keys):
        if short not in by_series:
            continue
        for long in keys[i + 1 :]:
            if not long.startswith(short + " "):
                continue
            if {p.number for p in by_series[short]} & {p.number for p in by_series[long]}:
                continue
            target = by_series[long][0].series_title
            for p in by_series[short]:
                p.aliases.append(p.series_title)
                p.series_title = target
            by_series[long].extend(by_series.pop(short))
            break


class Kibook(PrestaShopSource):
    key = "kibook"
    name = "Kibook Ediciones"
    publisher = "Kibook"
    website = "https://kibookediciones.com"
    listing_path = "/4-tienda"
    trailing_numbers = True
    delay = 2.0
