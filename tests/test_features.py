from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from collection.models import CatalogVolume, Publisher, Review, Series, UserSeries, Volume, Wish
from social.activity import friends_activity
from social.models import Friendship

pytestmark = pytest.mark.django_db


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


class TestScanner:
    def test_lookup_and_add(self, client, user, berserk):
        client.force_login(user)
        resp = client.get(reverse("isbn_lookup"), {"isbn": "978-84-1111-111-2"})
        assert resp.context["vol"].number == 2 and not resp.context["owned"]
        vol = resp.context["vol"]
        client.post(reverse("isbn_add"), {"volume": vol.pk, "paid_pvp": "1"})
        entry = UserSeries.objects.get(user=user, series=berserk)
        v = entry.volumes.get(number=2)
        assert v.owned and v.price_paid == Decimal("9.95")
        assert client.get(reverse("isbn_lookup"), {"isbn": "9788411111112"}).context["owned"]

    def test_unknown_and_invalid(self, client, user):
        client.force_login(user)
        assert client.get(reverse("isbn_lookup"), {"isbn": "123"}).context["valid"] is False
        assert client.get(reverse("isbn_lookup"), {"isbn": "9788400000000"}).context["vol"] is None


def test_releases_only_my_series(client, user, berserk):
    other = Series.objects.create(title="Otro")
    CatalogVolume.objects.create(series=other, number=1, title="Otro 1", release_date=timezone.localdate(), source="t", source_id="x")
    UserSeries.objects.create(user=user, series=berserk)
    client.force_login(user)
    mine = [v.series.title for _, vols in client.get(reverse("releases")).context["months"] for v in vols]
    assert set(mine) == {"Berserk"}
    everything = [v.series.title for _, vols in client.get(reverse("releases") + "?ver=todas").context["months"] for v in vols]
    assert "Otro" in everything


class TestWishlist:
    def test_add_several_total_and_auto_remove_when_owned(self, client, user, berserk):
        client.force_login(user)
        client.post(reverse("wish_add"), {"series": berserk.pk, "number": "2 3", "priority": "1"})
        resp = client.get(reverse("wishlist"))
        assert resp.context["count"] == 2 and resp.context["total"] == Decimal("19.90")
        entry = UserSeries.objects.create(user=user, series=berserk)
        client.post(reverse("volume_cycle", args=[entry.pk, 2]))  # bought tomo 2
        assert list(Wish.objects.values_list("number", flat=True)) == [3]

    def test_priority_and_delete(self, client, user, berserk):
        wish = Wish.objects.create(user=user, series=berserk, number=1)
        client.force_login(user)
        client.post(reverse("wish_update", args=[wish.pk]), {"priority": "3"})
        wish.refresh_from_db()
        assert wish.priority == 3
        client.post(reverse("wish_update", args=[wish.pk]), {"delete": "1"})
        assert not Wish.objects.exists()


def test_reviews(client, user, other, berserk):
    client.force_login(user)
    client.post(reverse("review_save", args=[berserk.pk]), {"rating": "5", "text": "Obra maestra"})
    client.post(reverse("review_save", args=[berserk.pk]), {"rating": "9"})  # invalid, ignored
    assert Review.objects.get().rating == 5
    client.force_login(other)
    html = client.get(reverse("catalog_series", args=[berserk.pk])).content.decode()
    assert "Obra maestra" in html and "★ 5,0" in html  # Spanish decimal comma


def test_author_page(client, user, berserk):
    Series.objects.create(title="Gigantomaquia", author="Kentaro Miura")
    Series.objects.create(title="Otra", author="Kentaro Miurami")
    client.force_login(user)
    titles = [s.title for s in client.get(reverse("author", args=["Kentaro Miura"])).context["series"]]
    assert titles == ["Berserk", "Gigantomaquia"]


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


def test_statistics_page(client, user, berserk):
    entry = UserSeries.objects.create(user=user, series=berserk, price_per_volume="9.95", status="in_progress")
    Volume.objects.create(user_series=entry, number=1, owned=True, read=True)
    client.force_login(user)
    resp = client.get(reverse("statistics"))
    assert resp.status_code == 200
    assert sum(m["added"] for m in resp.context["monthly"]) == 1
    assert Volume.objects.get().read_on == timezone.localdate()


def test_friends_activity_respects_privacy(client, user, other, berserk):
    entry = UserSeries.objects.create(user=other, series=berserk)
    Volume.objects.create(user_series=entry, number=1, owned=True, read=True)
    assert friends_activity(user) == []  # not friends yet
    Friendship.objects.create(from_user=user, to_user=other, status="accepted")
    kinds = {a.kind for a in friends_activity(user)}
    assert kinds == {"added", "read"}
    other.visibility = "private"
    other.save()
    assert friends_activity(user) == []


def test_share_card(client, user, berserk):
    entry = UserSeries.objects.create(user=user, series=berserk)
    Volume.objects.create(user_series=entry, number=1, owned=True)
    client.force_login(user)
    resp = client.get(reverse("share_card", args=[user.username]))
    assert resp["Content-Type"] == "image/png" and resp.content[:4] == b"\x89PNG"
    client.logout()
    assert client.get(reverse("share_card", args=[user.username])).status_code == 404  # friends-only by default
