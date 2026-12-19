import pytest
from django.urls import reverse

from collection.models import CatalogVolume, Series, UserSeries

pytestmark = pytest.mark.django_db


class TestBudget:
    def test_month_spending_upcoming_and_over_budget(self, client, user):
        from datetime import date, timedelta
        from decimal import Decimal

        from collection.budget import month_budget
        from collection.models import Volume

        today = date(2026, 10, 8)
        series = Series.objects.create(title="Frieren")
        entry = UserSeries.objects.create(user=user, series=series, price_per_volume=Decimal("9"))
        Volume.objects.create(user_series=entry, number=13, owned=True, price_paid=Decimal("8.50"), acquired_on=today)
        Volume.objects.create(user_series=entry, number=12, owned=True, acquired_on=date(2026, 9, 1))  # last month
        CatalogVolume.objects.create(series=series, number=14, title="Frieren 14", source="t", source_id="14", price=Decimal("9"), release_date=today + timedelta(days=5))
        CatalogVolume.objects.create(series=series, number=15, title="Frieren 15", source="t", source_id="15", price=Decimal("9"), release_date=date(2026, 11, 3))  # next month
        CatalogVolume.objects.create(series=series, number=13, title="Frieren 13", source="t", source_id="13", release_date=today + timedelta(days=1))  # already owned

        b = month_budget(user, today)
        assert (b.spent, b.bought, len(b.upcoming), b.upcoming_cost) == (Decimal("8.50"), 1, 1, Decimal("9"))
        assert b.budget is None and not b.over

        user.monthly_budget = Decimal("15")
        b = month_budget(user, today)
        assert b.left == Decimal("6.50") and b.over and b.month_name == "octubre"

        user.save()
        client.force_login(user)
        html = client.get(reverse("dashboard")).content.decode()
        assert "Gasto de" in html and "Presupuesto: 15,00 €" in html
