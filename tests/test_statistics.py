import pytest
from django.urls import reverse
from django.utils import timezone

from collection.models import UserSeries, Volume

pytestmark = pytest.mark.django_db


def test_statistics_page(client, user, berserk):
    entry = UserSeries.objects.create(user=user, series=berserk, price_per_volume="9.95", status="in_progress")
    Volume.objects.create(user_series=entry, number=1, owned=True, read=True)
    client.force_login(user)
    resp = client.get(reverse("statistics"))
    assert resp.status_code == 200
    assert sum(m["added"] for m in resp.context["monthly"]) == 1
    assert Volume.objects.get().read_on == timezone.localdate()
