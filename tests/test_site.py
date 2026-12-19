import pytest
from django.urls import reverse

from collection.models import Series, UserSeries

pytestmark = pytest.mark.django_db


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


pytestmark = pytest.mark.django_db


def test_donation_link_only_when_configured(client, settings):
    assert "Invítame a un tomo" not in client.get("/").content.decode()
    settings.DONATION_URL = "https://ko-fi.com/ejemplo"
    assert "https://ko-fi.com/ejemplo" in client.get("/").content.decode()
