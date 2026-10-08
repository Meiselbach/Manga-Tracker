"""Shared plumbing for publisher catalogue importers.

Each source yields `Product`s (one physical volume each). `ingest` groups them into `Series`,
matches series that users already created by hand or from Excel, and upserts `CatalogVolume`s.
"""

import json
import logging
import re
import time
import unicodedata
from difflib import get_close_matches
import urllib.error
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from ..models import CatalogVolume, Publisher, Series

log = logging.getLogger(__name__)

USER_AGENT = "MangaShelf-catalog/0.1 (catalogo de coleccionistas; respeta robots.txt)"


# --- text helpers --------------------------------------------------------------------------


def norm(text: str) -> str:
    """Accent-, case- and punctuation-insensitive key used to match series titles."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


# Edition markers that make a product a variant of the same volume, not a different volume.
EDITION_RE = re.compile(
    r"\s*[\(\[]?\s*\b(ed(?:ici[oó]n|\.)\s*(?:especial|limitada|coleccionista|tapa (?:dura|blanda))[^)\]\d]*"
    r"|tapa (?:dura|blanda)|edici[oó]n \w+ con [^)\]\d]*)\s*[\)\]]?",
    re.I,
)
VARIANT_RE = re.compile(r"\s*\((edici[oó]n [^)]*|ed\. [^)]*|limitada[^)]*|especial[^)]*|con [^)]*)\)\s*$", re.I)
NUMBER_RES = [
    re.compile(
        r"^(?P<series>.+?)[,.:\s]+(?:vol(?:umen)?\.?|tomo|n[º°o]\.?|n[uú]m\.?|#)\s*(?P<num>\d{1,3})\b(?P<rest>.*)$", re.I
    ),
    re.compile(r"^(?P<series>.+?)\s+(?P<num>\d{1,3})(?P<rest>\s*(?:\(.*\))?)$"),
]
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}
ROMAN_RE = re.compile(r"^(?P<series>.+?)\s+(?P<num>X|IX|VI{0,3}|IV|I{1,3})\b(?P<rest>.*)$")
# «Segunda edición» is just a reprint of the same volume, not a different edition.
REPRINT_RE = re.compile(
    r"^(primera|segunda|tercera|cuarta|quinta|sexta|s[eé]ptima|octava|novena|d[eé]cima|\d+\.?[ªao]?)\s+edici[oó]n$", re.I
)
REPRINT_PAREN_RE = re.compile(
    r"\s*\((?:primera|segunda|tercera|cuarta|quinta|sexta|s[eé]ptima|octava|novena|d[eé]cima|\d+\.?[ªao]?)\s+edici[oó]n\)",
    re.I,
)
LOWER_WORDS = {"a", "al", "de", "del", "el", "en", "la", "las", "los", "no", "o", "y", "e", "con", "por", "para", "un", "una"}


def tidy_title(title: str) -> str:
    """Fix SHOUTED store titles («YUUAN NO KANATA : Tras la oscuridad VOL.2» → «Yuuan no Kanata: Tras la oscuridad Vol.2»)."""
    title = re.sub(r"\s+:", ":", " ".join(title.split()))
    words = title.split()
    out = []
    for i, w in enumerate(words):
        core = re.sub(r"[^A-Za-zÀ-ÿ]", "", w)
        if core.isupper() and len(core) > 1 and core not in ROMAN:
            starts_clause = i == 0 or out[-1].endswith((".", ":", "!", "?"))
            w = w.lower() if (not starts_clause and core.lower() in LOWER_WORDS) else w.capitalize()
        out.append(w)
    return " ".join(out)


def split_title(title: str, trailing_number: bool = True) -> tuple[str, int | None, str]:
    """«Atelier of Witch Hat, Vol. 9 (Edición especial)» → ("Atelier of Witch Hat", 9, "Edición especial").

    `trailing_number` also accepts «Chainsaw Man 23»; turn it off for stores that always write «Vol.»
    so titles like «Mob Psycho 100» are not mistaken for volume 100. Roman numerals after the title
    («Antengai III Espiral de recuerdos») count as volume numbers.
    """
    title = " ".join(title.split())
    title = REPRINT_PAREN_RE.sub("", title)
    edition = ""
    if (m := EDITION_RE.search(title)) and m.start() > 0:
        edition = m.group(1).strip()
        title = (title[: m.start()] + " " + title[m.end() :]).strip()
        title = " ".join(title.split())
    for rx in NUMBER_RES if trailing_number else NUMBER_RES[:1]:
        m = rx.match(title)
        if m:
            series = m.group("series").strip(" ,.:-–—")
            rest = m.group("rest").strip().strip("() ")
            if series:
                variant = edition or rest
                return series, int(m.group("num")), "" if REPRINT_RE.match(variant) else variant
    if m := ROMAN_RE.match(title):
        return m.group("series").strip(" ,.:-"), ROMAN[m.group("num")], edition
    if m := VARIANT_RE.search(title):
        edition = edition or m.group(1)
        title = title[: m.start()]
    return title.strip(" ,.:-"), None, edition


SPECIAL_EDITION_RE = re.compile(r"especial|limitad|coleccionista|deluxe|dura|box|cofre|pack", re.I)


def variant_rank(variant: str) -> int:
    """Regular edition first, then plain variants (tapa blanda…), special editions last."""
    if not variant:
        return 0
    return 2 if SPECIAL_EDITION_RE.search(variant) else 1


def image_hash(data: bytes) -> int:
    """64-bit difference hash: visually similar images give hashes a few bits apart."""
    import io

    from PIL import Image

    im = Image.open(io.BytesIO(data)).convert("L").resize((9, 8))
    px = list(im.get_flattened_data()) if hasattr(im, "get_flattened_data") else list(im.getdata())
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
    return bits


def hash_distance(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def isbn13(value) -> str:
    digits = re.sub(r"[^0-9Xx]", "", str(value or ""))
    return digits if re.fullmatch(r"97[89]\d{10}", digits) else ""


# --- HTTP ------------------------------------------------------------------------------------


class Http:
    """Tiny polite HTTP client: fixed delay between requests, retries on 429/5xx."""

    def __init__(self, delay: float = 1.0, retries: int = 3, timeout: int = 40):
        self.delay, self.retries, self.timeout = delay, retries, timeout
        self._last = 0.0
        self.requests = 0

    def get(self, url: str, *, accept: str = "*/*", headers: dict | None = None) -> str:
        for attempt in range(self.retries + 1):
            wait = self.delay - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            self.requests += 1
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept, **(headers or {})})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    charset = resp.headers.get_content_charset() or "utf-8"
                    return resp.read().decode(charset, errors="replace")
            except urllib.error.HTTPError as exc:
                if exc.code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    pause = float(exc.headers.get("Retry-After") or 0) or 15 * (attempt + 1)
                    log.warning("HTTP %s en %s, espero %ss", exc.code, url, pause)
                    time.sleep(pause)
                    continue
                raise
            except urllib.error.URLError:
                if attempt < self.retries:
                    time.sleep(10 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("unreachable")

    def get_bytes(self, url: str) -> bytes:
        wait = self.delay - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        self.requests += 1
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return resp.read()

    def json(self, url: str, headers: dict | None = None):
        return json.loads(self.get(url, accept="application/json", headers=headers))


# --- products & sources ------------------------------------------------------------------------


@dataclass
class Product:
    source_id: str
    title: str
    series_title: str
    number: int
    variant: str = ""
    isbn: str = ""
    price: Decimal | None = None
    cover_url: str = ""
    shop_url: str = ""
    release_date: date | None = None
    authors: list[str] = field(default_factory=list)
    original_title: str = ""
    demographic: str = ""
    single_volume: bool = False
    total: int | None = None  # announced size of the whole series, when the store says it
    aliases: list[str] = field(default_factory=list)  # other names the series is known by
    language: str = "es"
    series_url: str = ""  # the series' own page in the store, if it has one
    gallery: list[str] = field(default_factory=list)  # every image of the product, when the store has several
    available: bool | None = None  # in stock at the shop; None if the source doesn't say


class Source:
    key = ""  # stable id stored in the database
    name = ""  # human name
    publisher = ""  # canonical publisher name (matches what collectors write, e.g. «Milky Way»)
    website = ""
    delay = 1.0  # seconds between requests (respect robots.txt Crawl-delay)

    def products(self, http: Http, limit: int | None = None):
        raise NotImplementedError

    def known_volumes(self) -> dict[str, CatalogVolume]:
        """Volumes already imported with full details, so slow sources can skip their pages."""
        return {v.source_id: v for v in CatalogVolume.objects.filter(source=self.key).exclude(isbn="")}


def choose_covers(http: Http, products: list[Product]) -> None:
    """Special editions are often shown with a promo shot (the box, the extras) instead of the cover.
    When such a product has several images and the same volume exists in a more regular edition,
    use the image that looks most like the regular edition's cover."""
    by_volume = defaultdict(list)
    for p in products:
        by_volume[(norm(p.series_title), p.number)].append(p)
    hashes: dict[str, int | None] = {}

    def fingerprint(url):
        if url not in hashes:
            try:
                hashes[url] = image_hash(http.get_bytes(url))
            except Exception as exc:  # unreadable image: just don't use it for comparisons
                log.warning("No puedo analizar la imagen %s (%s)", url, exc)
                hashes[url] = None
        return hashes[url]

    for items in by_volume.values():
        items.sort(key=lambda p: variant_rank(p.variant))
        reference = items[0]
        if not reference.cover_url:
            continue
        for p in items[1:]:
            if len(p.gallery) < 2 or variant_rank(p.variant) <= variant_rank(reference.variant):
                continue
            ref = fingerprint(reference.cover_url)
            scored = [(hash_distance(ref, h), url) for url in p.gallery if ref is not None and (h := fingerprint(url)) is not None]
            if scored:
                p.cover_url = min(scored)[1]


# --- ingest ------------------------------------------------------------------------------------


@dataclass
class IngestStats:
    products: int = 0
    series_created: int = 0
    series_matched: int = 0
    volumes_created: int = 0
    volumes_updated: int = 0
    new_volume_ids: list = field(default_factory=list)
    previously_known_series: set = field(default_factory=set)
    sold_out_ids: list = field(default_factory=list)  # were in stock, now aren't
    restocked_ids: list = field(default_factory=list)  # were sold out, available again (reprint)

    def __str__(self):
        return (
            f"{self.products} productos → {self.series_created} series nuevas, "
            f"{self.series_matched} ya existentes; {self.volumes_created} tomos nuevos, "
            f"{self.volumes_updated} actualizados"
        )


def _match_claimable(key, items, claimable):
    """Find a collector-made series that is this one under another name or with a small typo."""
    if not claimable:
        return None
    keys = [key] + [norm(a) for p in items for a in p.aliases if norm(a)]
    for k in keys:
        if k in claimable:
            return claimable[k]
    for k in keys:
        if len(k) >= 5 and (close := get_close_matches(k, list(claimable), n=1, cutoff=0.88)):
            return claimable[close[0]]
    return None


def get_publisher(name: str, website: str = "") -> Publisher:
    publisher = Publisher.objects.filter(name__iexact=name).first() or Publisher.objects.create(name=name)
    if website and publisher.website != website:
        publisher.website = website
        publisher.save(update_fields=["website"])
    return publisher


@transaction.atomic
def ingest(source: Source, products: list[Product]) -> IngestStats:
    stats = IngestStats(products=len(products))
    publisher = get_publisher(source.publisher, source.website)

    groups: dict[str, list[Product]] = defaultdict(list)
    names: dict[str, str] = {}
    for p in products:
        key = norm(p.series_title)
        groups[key].append(p)
        names.setdefault(key, p.series_title)

    existing = {norm(s.title): s for s in Series.objects.filter(publisher=publisher)}
    # Series typed by collectors (Excel, forms) that no catalogue has claimed yet: fuzzy-match them.
    claimable = {
        norm(s.title): s
        for s in Series.objects.filter(publisher=publisher, catalog_volumes__isnull=True).exclude(source=source.key)
        if norm(s.title) not in groups  # an exact title match always beats an alias or a fuzzy match
    }
    known = {
        (v.source, v.source_id): v for v in CatalogVolume.objects.filter(source=source.key).select_related("series")
    }
    old_covers = {v.cover_url for v in known.values() if v.cover_url}  # covers this source set before
    stats.previously_known_series = set(
        CatalogVolume.objects.filter(series__publisher=publisher).values_list("series_id", flat=True)
    )

    for key, items in groups.items():
        items.sort(key=lambda p: (p.number, variant_rank(p.variant)))
        first = items[0]
        series = existing.get(key) or _match_claimable(key, items, claimable)
        if series is None:
            series = Series.objects.create(
                title=names[key], publisher=publisher, source=source.key, language=first.language
            )
            stats.series_created += 1
        else:
            stats.series_matched += 1
            if norm(series.title) != key:
                log.info("«%s» enlazada con «%s»", series.title, names[key])
                existing.pop(norm(series.title), None)  # its old name must not attract other groups
                series.title = names[key]  # use the publisher's official title
                series.save(update_fields=["title"])
        existing[key] = series
        claimable = {k: v for k, v in claimable.items() if v.pk != series.pk}

        changed = set()
        top = max([p.number for p in items] + [p.total or 0 for p in items])
        if first.single_volume and len(items) == 1 and not first.total:
            top = 1
        if not series.total_volumes or series.total_volumes < top:
            series.total_volumes = top
            changed.add("total_volumes")
        from_this_source = series.source == source.key or series.cover_url in old_covers
        if first.cover_url and (not series.cover_url or from_this_source):
            if series.cover_url != first.cover_url:
                series.cover_url = first.cover_url
                changed.add("cover_url")
        shop = next((p.series_url for p in items if p.series_url), "") or first.shop_url
        if shop and series.shop_url != shop and (not series.shop_url or series.source == source.key):
            series.shop_url = shop
            changed.add("shop_url")
        authors = ", ".join(dict.fromkeys(a for p in items for a in p.authors))
        if authors and not series.author:
            series.author = authors[:200]
            changed.add("author")
        for attr in ("original_title", "demographic"):
            value = next((getattr(p, attr) for p in items if getattr(p, attr)), "")
            if value and not getattr(series, attr):
                setattr(series, attr, value[:200])
                changed.add(attr)
        if not series.source and series.created_by_id is None:
            series.source = source.key
            changed.add("source")
        if changed:
            series.save(update_fields=sorted(changed))

        for p in items:
            values = {
                "series": series,
                "number": p.number,
                "variant": p.variant[:80],
                "title": p.title[:250],
                "isbn": p.isbn,
                "price": p.price,
                "cover_url": p.cover_url,
                "shop_url": p.shop_url,
                "release_date": p.release_date,
            }
            vol = known.get((source.key, p.source_id))
            if p.available is not None:
                values["available"] = p.available
                if vol is None or vol.available != p.available:
                    values["available_changed_at"] = timezone.now()
                if vol is not None and vol.available is not None and vol.available != p.available:
                    (stats.restocked_ids if p.available else stats.sold_out_ids).append(vol.pk)
            if vol is None:
                new = CatalogVolume.objects.create(source=source.key, source_id=p.source_id, **values)
                stats.volumes_created += 1
                stats.new_volume_ids.append(new.pk)
            elif any(getattr(vol, k) != v for k, v in values.items()):
                for k, v in values.items():
                    setattr(vol, k, v)
                vol.save()
                stats.volumes_updated += 1
    return stats
