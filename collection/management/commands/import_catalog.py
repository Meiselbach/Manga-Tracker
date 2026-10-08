"""Import publisher catalogues (volumes with ISBN, cover and shop link).

    python manage.py import_catalog milkyway
    python manage.py import_catalog all
    python manage.py import_catalog milkyway --limit 50 --dry-run
"""

import time

from django.core.management.base import BaseCommand, CommandError

from collection.catalog.base import Http, ingest
from collection.catalog.sources import SOURCES
from collection.notify import notify_followed_authors, notify_new_volumes, notify_stock_changes, send_email_digests


class Command(BaseCommand):
    help = "Importa el catálogo de una o varias editoriales."

    def add_arguments(self, parser):
        parser.add_argument("source", help=f"Una de: {', '.join(SOURCES)} o «all»")
        parser.add_argument("--limit", type=int, help="Máximo de productos (para pruebas)")
        parser.add_argument("--dry-run", action="store_true", help="Descarga y muestra, sin guardar")

    def handle(self, source, limit=None, dry_run=False, **options):
        keys = list(SOURCES) if source == "all" else [source]
        for key in keys:
            if key not in SOURCES:
                raise CommandError(f"Fuente desconocida «{key}». Disponibles: {', '.join(SOURCES)}")
            src = SOURCES[key]()
            http = Http(delay=src.delay)
            started = time.monotonic()
            self.stdout.write(f"→ {src.name}: descargando…")
            products = src.products(http, limit=limit)
            elapsed = time.monotonic() - started
            self.stdout.write(f"  {len(products)} productos en {http.requests} peticiones ({elapsed:.0f} s)")
            if dry_run:
                for p in products[:25]:
                    self.stdout.write(f"  · {p.series_title} #{p.number} {p.variant} | {p.isbn} | {p.price} € | {', '.join(p.authors)}")
                continue
            stats = ingest(src, products)
            self.stdout.write(self.style.SUCCESS(f"  {stats}"))
            notified = notify_new_volumes(stats.new_volume_ids, previously_known_series=stats.previously_known_series)
            notified += notify_followed_authors(stats.new_volume_ids)
            notified += notify_stock_changes(stats.sold_out_ids, stats.restocked_ids)
            if notified:
                self.stdout.write(f"  {notified} avisos de tomos nuevos")
        if not dry_run and (sent := send_email_digests()):
            self.stdout.write(f"Emails de avisos enviados a {sent} usuarios")
