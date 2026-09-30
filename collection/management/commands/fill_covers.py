"""Fill in missing covers from Norma Comics, whose images are named after the ISBN.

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


def norma_comics_cover(isbn: str) -> str:
    return NORMA_COMICS_IMAGE.format(a=isbn[0], b=isbn[1], isbn=isbn)


class Command(BaseCommand):
    help = "Busca en Norma Comics las portadas que faltan (por ISBN)."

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
                .select_related("series")
            )
        if limit:
            missing = missing[:limit]
        http = Http(delay=10.0, retries=1)
        found = 0
        volumes = list(missing)
        self.stdout.write(f"{len(volumes)} tomos con ISBN y sin portada")
        for n, vol in enumerate(volumes, 1):
            url = norma_comics_cover(vol.isbn)
            try:
                data = http.get_bytes(url)
            except urllib.error.HTTPError:
                continue
            except Exception as exc:
                self.stderr.write(f"  {vol.title}: {exc}")
                continue
            if len(data) < 2000:  # placeholder or empty response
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
