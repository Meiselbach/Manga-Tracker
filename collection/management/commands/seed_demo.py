"""Create local demo users (and optionally import an Excel) to try the app.

    python manage.py seed_demo --excel "C:/Users/me/Downloads/Mangas.xlsx"

Demo accounts (local development only): demo / manga-demo-2026 and amigo / manga-demo-2026.
"""

from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from collection.importer import apply_import, parse_workbook
from collection.models import Series, UserSeries, Volume
from social.models import Friendship

DEMO_PASSWORD = "manga-demo-2026"


class Command(BaseCommand):
    help = "Create demo users for local development."

    def add_arguments(self, parser):
        parser.add_argument("--excel", help="Excel file to import into the demo account")

    def handle(self, *args, excel=None, **options):
        User = get_user_model()
        demo, _ = User.objects.get_or_create(username="demo", defaults={"display_name": "Demo Coleccionista"})
        friend, _ = User.objects.get_or_create(
            username="amigo", defaults={"display_name": "Nami", "bio": "Junji Ito y poco más.", "show_prices": True}
        )
        for u in (demo, friend):
            u.set_password(DEMO_PASSWORD)
            u.save()
        Friendship.objects.get_or_create(from_user=friend, to_user=demo, defaults={"status": "accepted"})

        if excel:
            path = Path(excel)
            if not path.exists():
                raise CommandError(f"No existe {path}")
            with path.open("rb") as fh:
                rows = parse_workbook(fh)
            created, updated = apply_import(demo, [r.to_dict() for r in rows])
            self.stdout.write(f"Importadas {created} series nuevas, {updated} actualizadas.")

        # Give the friend a small shelf that overlaps with the demo collection.
        for title in ("Uzumaki", "Gyo", "Berserk", "Monster"):
            series = Series.objects.filter(title__iexact=title).first()
            if series is None:
                continue
            entry, made = UserSeries.objects.get_or_create(
                user=friend, series=series, defaults={"status": "in_progress", "price_per_volume": "9.95"}
            )
            if made:
                upto = min(series.total_volumes or 1, 3)
                Volume.objects.bulk_create(
                    Volume(user_series=entry, number=n, owned=True, read=n == 1) for n in range(1, upto + 1)
                )
        self.stdout.write(self.style.SUCCESS("Usuarios demo listos: demo y amigo (contraseña en el docstring)."))
