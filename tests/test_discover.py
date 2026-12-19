import pytest
from django.urls import reverse

from collection.models import CatalogVolume, Series, UserSeries, Volume

pytestmark = pytest.mark.django_db


def test_discover_prefers_my_authors(client, user, berserk):
    giganto = Series.objects.create(title="Gigantomaquia", author="Kentaro Miura")
    CatalogVolume.objects.create(series=giganto, number=1, title="Gigantomaquia", source="t", source_id="g")
    random_series = Series.objects.create(title="Algo", author="Nadie")
    CatalogVolume.objects.create(series=random_series, number=1, title="Algo 1", source="t", source_id="a")
    entry = UserSeries.objects.create(user=user, series=berserk)
    Volume.objects.create(user_series=entry, number=1, owned=True)
    client.force_login(user)
    items = client.get(reverse("discover")).context["items"]
    assert items[0][0] == giganto and "Kentaro Miura" in items[0][1]
    assert berserk not in [s for s, _, _ in items]
