from decimal import Decimal

import pytest
from django.urls import reverse

from collection.models import Series, UserSeries, Wish

pytestmark = pytest.mark.django_db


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


pytestmark = pytest.mark.django_db


class TestGiftList:
    def test_share_reserve_and_owner_never_sees_it(self, client, user, other):
        from collection.models import Wish

        series = Series.objects.create(title="Monster")
        wish = Wish.objects.create(user=user, series=series, number=3)
        client.force_login(user)
        assert reverse("gift_list", args=["x"]) not in client.get(reverse("wishlist")).content.decode()
        client.post(reverse("wishlist_share"))
        user.refresh_from_db()
        token = user.wishlist_token
        assert len(token) >= 16 and token in client.get(reverse("wishlist")).content.decode()

        # A relative without an account reserves the volume.
        client.logout()
        page = client.get(reverse("gift_list", args=[token]))
        assert page.status_code == 200 and "Monster 3" in page.content.decode()
        client.post(reverse("gift_reserve", args=[token, wish.pk]), {"name": "Tía Ana"})
        wish.refresh_from_db()
        assert wish.reserved_by == "Tía Ana"
        assert "Lo regalas tú" in client.get(reverse("gift_list", args=[token])).content.decode()

        # Someone else can't take it or undo it.
        other_visitor = type(client)()
        other_visitor.post(reverse("gift_reserve", args=[token, wish.pk]), {"undo": "1"})
        wish.refresh_from_db()
        assert wish.reserved_by == "Tía Ana"

        # The owner is sent to their normal wishlist, which doesn't mention the reservation.
        client.force_login(user)
        resp = client.get(reverse("gift_list", args=[token]))
        assert resp.status_code == 302
        assert "Tía Ana" not in client.get(reverse("wishlist")).content.decode()

        # Turning sharing off kills the link and clears reservations.
        client.post(reverse("wishlist_share"), {"off": "1"})
        client.logout()
        assert client.get(reverse("gift_list", args=[token])).status_code == 404
        wish.refresh_from_db()
        assert wish.reserved_key == ""

    def test_unknown_token_is_404(self, client):
        assert client.get(reverse("gift_list", args=["nope"])).status_code == 404
