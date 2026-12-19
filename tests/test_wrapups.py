from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from collection.models import Review, Series, UserSeries, Volume
from collection.views.wrapups import year_summary

pytestmark = pytest.mark.django_db


def test_year_summary_and_page(client, user):
    series = Series.objects.create(title="Monster", author="Naoki Urasawa", total_volumes=2)
    entry = UserSeries.objects.create(user=user, series=series, price_per_volume=Decimal("10"))
    year = timezone.localdate().year
    Volume.objects.create(user_series=entry, number=1, owned=True, read=True, acquired_on=date(year, 3, 2))
    Volume.objects.create(user_series=entry, number=2, owned=True, acquired_on=date(year, 3, 20))
    Review.objects.create(user=user, series=series, rating=5)
    s = year_summary(user, year)
    assert (s["added"], s["read"], s["spent"]) == (2, 1, Decimal("20"))
    assert s["top_month"] == ("marzo", 2) and s["top_author"][0] == "Naoki Urasawa"
    assert [e.series.title for e in s["series_completed"]] == ["Monster"]
    assert s["favorite"].series == series
    client.force_login(user)
    assert client.get(reverse("year_review")).status_code == 200
    img = client.get(reverse("year_review_image", args=[year]))
    assert img.content[:4] == b"\x89PNG"


pytestmark = pytest.mark.django_db


def test_month_review_summary_page_and_image(client, user):
    from datetime import date
    from decimal import Decimal

    from collection.models import Volume
    from collection.views.wrapups import month_summary

    series = Series.objects.create(title="Monster", author="Naoki Urasawa", total_volumes=2)
    entry = UserSeries.objects.create(user=user, series=series, price_per_volume=Decimal("10"))
    Volume.objects.create(user_series=entry, number=1, owned=True, read=True, acquired_on=date(2026, 9, 3), read_on=date(2026, 9, 20), price_paid=Decimal("9.50"))
    Volume.objects.create(user_series=entry, number=2, owned=True, acquired_on=date(2026, 9, 25))
    other_series = Series.objects.create(title="Pluto")
    e2 = UserSeries.objects.create(user=user, series=other_series, price_per_volume=Decimal("8"))
    Volume.objects.create(user_series=e2, number=1, owned=True, acquired_on=date(2026, 8, 30))  # previous month

    s = month_summary(user, 2026, 9)
    assert (s["added"], s["read"], s["spent"], s["prev_spent"]) == (2, 1, Decimal("19.50"), Decimal("8"))
    assert [e.series.title for e in s["series_completed"]] == ["Monster"] and s["big_label"] == "SEP"

    client.force_login(user)
    assert "Septiembre 2026" in client.get(reverse("month_review_month", args=[2026, 9])).content.decode()
    assert client.get(reverse("month_review_image", args=[2026, 9])).content[:4] == b"\x89PNG"
    assert client.get(reverse("month_review_month", args=[2026, 13])).status_code == 404
