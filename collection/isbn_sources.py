"""Look up an ISBN that isn't in our catalogue in public book databases, to pre-fill the «add it» form.

Order: Google Books (best coverage of recent Spanish editions; reliable with GOOGLE_BOOKS_API_KEY) and then
Open Library. Each answer is cached for a day so rescanning the same book doesn't hit the APIs again.
Failures are silent: the user just gets an empty form to fill in by hand.
"""

import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.cache import cache

from .catalog.base import USER_AGENT, split_title

log = logging.getLogger(__name__)
TIMEOUT = 6
CACHE_SECONDS = 24 * 3600


def _get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _year(text: str) -> int | None:
    m = re.search(r"(19|20)\d{2}", text or "")
    return int(m.group(0)) if m else None


def google_books(isbn: str) -> dict | None:
    params = {"q": f"isbn:{isbn}"}
    if settings.GOOGLE_BOOKS_API_KEY:
        params["key"] = settings.GOOGLE_BOOKS_API_KEY
    data = _get_json("https://www.googleapis.com/books/v1/volumes?" + urllib.parse.urlencode(params))
    items = data.get("items") or []
    if not items:
        return None
    info = items[0].get("volumeInfo", {})
    title = " ".join(filter(None, [info.get("title", ""), info.get("subtitle", "")])).strip()
    cover = (info.get("imageLinks") or {}).get("thumbnail", "")
    if cover:
        cover = cover.replace("http://", "https://").replace("&edge=curl", "")
    return {
        "title": title,
        "author": ", ".join(info.get("authors") or []),
        "publisher": info.get("publisher", ""),
        "year": _year(info.get("publishedDate", "")),
        "cover_url": cover,
        "source": "Google Books",
    }


def open_library(isbn: str) -> dict | None:
    data = _get_json(f"https://openlibrary.org/api/books?bibkeys=ISBN:{isbn}&format=json&jscmd=data")
    book = data.get(f"ISBN:{isbn}")
    if not book:
        return None
    return {
        "title": book.get("title", ""),
        "author": ", ".join(a.get("name", "") for a in book.get("authors") or []),
        "publisher": ", ".join(p.get("name", "") for p in book.get("publishers") or []),
        "year": _year(book.get("publish_date", "")),
        "cover_url": (book.get("cover") or {}).get("large", ""),
        "source": "Open Library",
    }


def lookup_isbn(isbn: str) -> dict:
    """Best guess for a new catalogue entry: title split into series + volume number, author, publisher…"""
    key = f"isbn-lookup:{isbn}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    found = None
    for source in (google_books, open_library):
        try:
            found = source(isbn)
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            log.info("Búsqueda de ISBN %s en %s falló: %s", isbn, source.__name__, exc)
            continue
        if found and found.get("title"):
            break
        found = None
    guess = {"title": "", "series_title": "", "number": None, "author": "", "publisher": "", "year": None, "cover_url": "", "source": ""}
    if found:
        series_title, number, _ = split_title(found["title"])
        guess.update(found, series_title=series_title or found["title"], number=number)
    cache.set(key, guess, CACHE_SECONDS)
    return guess
