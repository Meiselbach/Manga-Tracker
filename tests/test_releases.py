import pytest
from django.urls import reverse
from django.utils import timezone

from collection.models import CatalogVolume, Series, UserSeries

pytestmark = pytest.mark.django_db


def test_releases_only_my_series(client, user, berserk):
    other = Series.objects.create(title="Otro")
    CatalogVolume.objects.create(series=other, number=1, title="Otro 1", release_date=timezone.localdate(), source="t", source_id="x")
    UserSeries.objects.create(user=user, series=berserk)
    client.force_login(user)
    mine = [v.series.title for _, vols in client.get(reverse("releases")).context["months"] for v in vols]
    assert set(mine) == {"Berserk"}
    everything = [v.series.title for _, vols in client.get(reverse("releases") + "?ver=todas").context["months"] for v in vols]
    assert "Otro" in everything
