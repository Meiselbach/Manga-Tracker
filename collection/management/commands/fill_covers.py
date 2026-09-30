"""Fill in missing covers by ISBN: Norma Comics (Norma Editorial books) and Open Library.

    python manage.py fill_covers            # every volume with ISBN and no cover
    python manage.py fill_covers --limit 20

Norma Comics' robots.txt allows its media folder and asks for a 10 s crawl delay, which is respected.
A cover is only used when the volume has none of its own.
"""

import urllib.error

from django.core.management.base import BaseCommand

from collection.catalog.base import Http
from collection.models import CatalogVolume, Series

NORMA_COMICS_IMAGE = "https://www.normacomics.com/media/catalog/product/{a}/{b}/{isbn}.jpg"
OPEN_LIBRARY_IMAGE = "https://covers.openlibrary.org/b/isbn/{isbn}-L.jpg"


def norma_comics_cover(isbn: str) -> str:
    return NORMA_COMICS_IMAGE.format(a=isbn[0], b=isbn[1], isbn=isbn)


# Norma Comics serves its red «N» logo (~7.5 KB PNG) instead of a 404 when it doesn't have the book.
# Real covers are far bigger; the hash check also catches the logo if they ever resize it.
PLACEHOLDER_HASH = None


def is_placeholder(data: bytes) -> bool:
    global PLACEHOLDER_HASH
    if len(data) < 20_000:
        return True
    try:
        from PIL import Image  # noqa: F401

        from collection.catalog.base import hash_distance, image_hash

        if PLACEHOLDER_HASH is None:
            PLACEHOLDER_HASH = image_hash(PLACEHOLDER_PNG) if PLACEHOLDER_PNG else 0
        return bool(PLACEHOLDER_PNG) and hash_distance(image_hash(data), PLACEHOLDER_HASH) <= 6
    except Exception:
        return False


def _load_placeholder():
    from pathlib import Path

    path = Path(__file__).resolve().parent / "normacomics_placeholder.png"
    return path.read_bytes() if path.exists() else b""


PLACEHOLDER_PNG = _load_placeholder()


class Command(BaseCommand):
    help = "Busca por ISBN las portadas que faltan (Norma Comics y Open Library)."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int)
        parser.add_argument(
            "--replace",
            metavar="FUENTE",
            help="Sustituye también las portadas de esta fuente (p. ej. ecc, cuyas imágenes son pequeñas)",
        )

    def handle(self, limit=None, replace=None, **options):
        missing = CatalogVolume.objects.filter(cover_url="").exclude(isbn="").select_related("series")
        if replace:
            missing = (
                CatalogVolume.objects.filter(source=replace)
                .exclude(isbn="")
                .exclude(cover_url__startswith="https://www.normacomics.com/")
                .exclude(cover_url__startswith="https://covers.openlibrary.org/")
                .select_related("series")
            )
        if limit:
            missing = missing[:limit]
        norma_http = Http(delay=10.0, retries=1)  # Norma Comics robots.txt: Crawl-delay 10
        ol_http = Http(delay=3.0, retries=1)  # Open Library covers API: max ~100 requests / 5 min
        found = 0
        volumes = list(missing)
        self.stdout.write(f"{len(volumes)} tomos con ISBN y sin portada")
        for n, vol in enumerate(volumes, 1):
            url = self.find_cover(vol, norma_http, ol_http)
            if not url:
                continue
            old = vol.cover_url
            vol.cover_url = url
            vol.save(update_fields=["cover_url"])
            # The series cover follows if it was empty or was this volume's old (worse) image.
            Series.objects.filter(pk=vol.series_id, cover_url__in=["", old]).update(cover_url=url)
            found += 1
            if n % 20 == 0:
                self.stdout.write(f"  {n}/{len(volumes)} revisados, {found} portadas")
        self.stdout.write(self.style.SUCCESS(f"{found} portadas nuevas de {len(volumes)} tomos"))

    def find_cover(self, vol, norma_http, ol_http) -> str:
        # 1) Norma Comics names images after the ISBN, but only for books it has in stock under that
        #    name (in practice Norma Editorial's own, ISBN prefix 978-84-679). Others get a logo.
        if vol.isbn.startswith("97884679"):
            url = norma_comics_cover(vol.isbn)
            try:
                if not is_placeholder(norma_http.get_bytes(url)):
                    return url
            except urllib.error.HTTPError:
                pass
            except Exception as exc:
                self.stderr.write(f"  {vol.title}: {exc}")
        # 2) Open Library covers by ISBN (free API; ?default=false gives 404 when there is none).
        url = OPEN_LIBRARY_IMAGE.format(isbn=vol.isbn)
        try:
            data = ol_http.get_bytes(url + "?default=false")
        except urllib.error.HTTPError:
            return ""
        except Exception as exc:
            self.stderr.write(f"  {vol.title}: {exc}")
            return ""
        return url if len(data) > 5_000 else ""
