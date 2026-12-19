from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.utils import timezone

from collection.models import CatalogVolume, Publisher, Series


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user("luffy", password="x-pass-1234")


@pytest.fixture
def other(django_user_model):
    return django_user_model.objects.create_user("zoro", password="x-pass-1234")


@pytest.fixture
def berserk():
    series = Series.objects.create(
        title="Berserk", author="Kentaro Miura", total_volumes=3, publisher=Publisher.objects.create(name="Panini"), demographic="Seinen"
    )
    today = timezone.localdate()
    for n in (1, 2, 3):
        CatalogVolume.objects.create(
            series=series, number=n, title=f"Berserk {n}", isbn=f"978841111111{n}", price=Decimal("9.95"),
            shop_url=f"https://shop/b{n}", release_date=today + timedelta(days=10 * (n - 2)), source="t", source_id=str(n),
        )
    return series


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
