import pytest
from django.urls import reverse

from collection.catalog.base import Product, ingest
from collection.catalog.shopify import MilkyWay
from collection.models import Notification, Series, UserSeries, Volume
from collection.notify import send_email_digests

pytestmark = pytest.mark.django_db


def product(pid, series, number):
    return Product(source_id=str(pid), title=f"{series}, Vol. {number}", series_title=series, number=number)


class TestNotifications:
    def test_new_volume_notifies_followers_not_dropped_nor_owners(self, client, user, other, django_user_model, mailoutbox):
        ingest(MilkyWay(), [product(1, "Blue Period", 1)])  # first import: no one is notified
        series = Series.objects.get(title="Blue Period")
        UserSeries.objects.create(user=user, series=series)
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
