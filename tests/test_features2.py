from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from collection.catalog.base import Product, ingest
from collection.catalog.shopify import MilkyWay
from collection.features import year_summary
from collection.models import Notification, Review, Series, UserSeries, Volume
from collection.notify import send_email_digests

pytestmark = pytest.mark.django_db


def product(pid, series, number):
    return Product(source_id=str(pid), title=f"{series}, Vol. {number}", series_title=series, number=number)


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


class TestNotifications:
    def test_new_volume_notifies_followers_not_dropped_nor_owners(self, client, user, other, django_user_model, mailoutbox):
        ingest(MilkyWay(), [product(1, "Blue Period", 1)])  # first import: no one is notified
        series = Series.objects.get(title="Blue Period")
        follower = UserSeries.objects.create(user=user, series=series)
        UserSeries.objects.create(user=other, series=series, status="dropped")
        third = django_user_model.objects.create_user("nami", password="x-pass-1234", email="nami@example.com")
        owner = UserSeries.objects.create(user=third, series=series)
        Volume.objects.create(user_series=owner, number=2, owned=True)  # already bought it

        stats = ingest(MilkyWay(), [product(1, "Blue Period", 1), product(2, "Blue Period", 2)])
        from collection.notify import notify_new_volumes

        assert notify_new_volumes(stats.new_volume_ids, previously_known_series=stats.previously_known_series) == 1
        assert list(Notification.objects.values_list("user__username", flat=True)) == ["luffy"]

        user.email = "luffy@example.com"
        user.save()
        assert send_email_digests() == 1 and "Blue Period" in mailoutbox[0].subject
        assert send_email_digests() == 0  # not sent twice

        client.force_login(user)
        assert client.get(reverse("dashboard")).context["unread_notifications"] == 1
        client.get(reverse("notifications"))
        assert client.get(reverse("dashboard")).context["unread_notifications"] == 0

    def test_first_import_does_not_flood(self, user):
        series = Series.objects.create(title="Kasane", publisher=None)
        UserSeries.objects.create(user=user, series=series)
        stats = ingest(MilkyWay(), [product(1, "Kasane", 1)])
        from collection.notify import notify_new_volumes

        assert notify_new_volumes(stats.new_volume_ids, previously_known_series=stats.previously_known_series) == 0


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


class TestOffline:
    def test_service_worker_served_from_root(self, client):
        resp = client.get("/sw.js")
        assert resp["Content-Type"].startswith("application/javascript") and resp["Service-Worker-Allowed"] == "/"
        assert client.get("/offline/").status_code == 200

    def test_offline_urls_are_the_users_pages(self, client, user, other):
        mine = UserSeries.objects.create(user=user, series=Series.objects.create(title="A"))
        theirs = UserSeries.objects.create(user=other, series=Series.objects.create(title="B"))
        assert client.get("/offline/urls.json").json() == {"urls": []}
        client.force_login(user)
        urls = client.get("/offline/urls.json").json()["urls"]
        assert reverse("series_detail", args=[mine.pk]) in urls
        assert reverse("series_detail", args=[theirs.pk]) not in urls
