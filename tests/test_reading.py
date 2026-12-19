import pytest
from django.urls import reverse

from collection.models import Series, UserSeries, Volume

pytestmark = pytest.mark.django_db


class TestToRead:
    def test_pile_and_mark_read(self, client, user):
        series = Series.objects.create(title="Berserk", total_volumes=5)
        entry = UserSeries.objects.create(user=user, series=series)
        for n in (1, 2, 3):
            Volume.objects.create(user_series=entry, number=n, owned=True, read=n == 1)
        dropped = UserSeries.objects.create(user=user, series=Series.objects.create(title="Otra"), status="dropped")
        Volume.objects.create(user_series=dropped, number=1, owned=True)
        client.force_login(user)
        resp = client.get(reverse("to_read") + "?sugerir=1")
        assert resp.context["total"] == 2 and resp.context["dropped_unread"] == 1
        assert resp.context["pick"]["next"] == 2  # continue the series you're reading
        client.post(reverse("mark_read", args=[entry.pk, 2]))
        assert entry.volumes.get(number=2).read
