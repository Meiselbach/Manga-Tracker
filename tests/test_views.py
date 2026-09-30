import pytest
from django.urls import reverse

from collection.models import Series, UserSeries, Volume
from social.models import Friendship

pytestmark = pytest.mark.django_db


@pytest.fixture
def entry(user):
    series = Series.objects.create(title="Berserk", total_volumes=5)
    return UserSeries.objects.create(user=user, series=series, price_per_volume="10.00")


def test_signup_logs_in_and_lands_on_welcome(client, mailoutbox):
    resp = client.post(
        reverse("signup"),
        {
            "username": "nami",
            "email": "nami@example.com",
            "password1": "un-tomo-mas-2026",
            "password2": "un-tomo-mas-2026",
            "accept_terms": "on",
        },
    )
    assert resp.status_code == 302 and resp.url == reverse("welcome")
    assert client.get(reverse("welcome")).status_code == 200
    assert len(mailoutbox) == 1 and "/cuenta/verificar/" in mailoutbox[0].body


def test_pages_require_login(client):
    for name in ("dashboard", "collection", "series_add", "friends", "import_upload", "settings"):
        resp = client.get(reverse(name))
        assert resp.status_code == 302 and "/cuenta/entrar/" in resp.url


def test_main_pages_render(client, user, entry):
    client.force_login(user)
    for url in (
        reverse("dashboard"),
        reverse("collection"),
        reverse("collection") + "?view=table&status=in_progress&q=ber",
        reverse("series_detail", args=[entry.pk]),
        reverse("series_edit", args=[entry.pk]),
        reverse("series_add"),
        reverse("friends") + "?q=a",
        reverse("profile", args=[user.username]),
        reverse("settings"),
    ):
        assert client.get(url).status_code == 200, url


def test_add_series_with_volume_spec(client, user):
    client.force_login(user)
    resp = client.post(
        reverse("series_add"),
        {
            "title": "Monster",
            "author": "Naoki Urasawa",
            "publisher": "Planeta",
            "language": "es",
            "total_volumes": 9,
            "status": "in_progress",
            "price_per_volume": "9.95",
            "owned": "1-2, 5",
            "read": "1",
        },
    )
    entry = UserSeries.objects.get(user=user, series__title="Monster")
    assert resp.url == reverse("series_detail", args=[entry.pk])
    assert sorted(entry.volumes.filter(owned=True).values_list("number", flat=True)) == [1, 2, 5]
    assert list(entry.volumes.filter(read=True).values_list("number", flat=True)) == [1]


def test_add_rejects_volume_above_total(client, user):
    client.force_login(user)
    resp = client.post(
        reverse("series_add"),
        {"title": "X", "language": "es", "total_volumes": 3, "status": "in_progress", "price_per_volume": "8", "owned": "1-5"},
    )
    assert resp.status_code == 200
    assert not UserSeries.objects.exists()


def test_volume_cycle_goes_owned_read_none(client, user, entry):
    client.force_login(user)
    url = reverse("volume_cycle", args=[entry.pk, 2])
    client.post(url)
    assert Volume.objects.get(user_series=entry, number=2).owned
    client.post(url)
    vol = Volume.objects.get(user_series=entry, number=2)
    assert vol.owned and vol.read
    resp = client.post(url)
    assert not Volume.objects.filter(user_series=entry, number=2).exists()
    assert 'id="series-numbers"' in resp.content.decode()  # out-of-band header refresh


def test_volume_cycle_keeps_comment(client, user, entry):
    client.force_login(user)
    Volume.objects.create(user_series=entry, number=1, owned=True, read=True, comment="firmado")
    client.post(reverse("volume_cycle", args=[entry.pk, 1]))
    vol = Volume.objects.get(user_series=entry, number=1)
    assert not vol.owned and vol.comment == "firmado"


def test_volume_comment_edit(client, user, entry):
    client.force_login(user)
    resp = client.post(
        reverse("volume_edit", args=[entry.pk, 3]),
        {"owned": "on", "comment": "Edición con sobrecubierta", "price_paid": "12.50", "acquired_on": ""},
    )
    assert resp["HX-Trigger"] == "closeModal"
    vol = Volume.objects.get(user_series=entry, number=3)
    assert vol.comment == "Edición con sobrecubierta" and str(vol.price_paid) == "12.50"


def test_bulk_mark(client, user, entry):
    client.force_login(user)
    client.post(reverse("series_bulk", args=[entry.pk]), {"volumes": "1-4", "action": "own"})
    client.post(reverse("series_bulk", args=[entry.pk]), {"volumes": "1-2", "action": "read"})
    assert entry.volumes.filter(owned=True).count() == 4
    assert entry.volumes.filter(read=True).count() == 2


def test_cannot_touch_someone_elses_series(client, other, entry):
    client.force_login(other)
    assert client.get(reverse("series_detail", args=[entry.pk])).status_code == 404
    assert client.post(reverse("volume_cycle", args=[entry.pk, 1])).status_code == 404


class TestFriendsAndPrivacy:
    def test_request_accept_flow(self, client, user, other):
        client.force_login(user)
        client.post(reverse("friend_request", args=[other.username]))
        link = Friendship.objects.get()
        assert link.status == Friendship.Status.PENDING

        client.force_login(other)
        assert client.get(reverse("friends")).context["pending_request_count"] == 1
        client.post(reverse("friend_respond", args=[link.pk, "accept"]))
        link.refresh_from_db()
        assert link.status == Friendship.Status.ACCEPTED

    def test_mutual_request_auto_accepts(self, client, user, other):
        Friendship.objects.create(from_user=other, to_user=user)
        client.force_login(user)
        client.post(reverse("friend_request", args=[other.username]))
        assert Friendship.objects.get().status == Friendship.Status.ACCEPTED

    def test_friends_only_collection_hidden_from_strangers(self, client, user, other, entry):
        client.force_login(other)
        resp = client.get(reverse("profile", args=[user.username]))
        assert not resp.context["can_view"]
        assert client.get(reverse("profile_series", args=[user.username, entry.pk])).status_code == 302

        Friendship.objects.create(from_user=user, to_user=other, status=Friendship.Status.ACCEPTED)
        resp = client.get(reverse("profile", args=[user.username]))
        assert resp.context["can_view"]
        assert client.get(reverse("profile_series", args=[user.username, entry.pk])).status_code == 200

    def test_prices_and_notes_hidden_unless_shared(self, client, user, other, entry):
        Volume.objects.create(user_series=entry, number=1, owned=True, comment="nota secreta")
        Friendship.objects.create(from_user=user, to_user=other, status=Friendship.Status.ACCEPTED)
        client.force_login(other)
        html = client.get(reverse("profile_series", args=[user.username, entry.pk])).content.decode()
        assert "nota secreta" not in html and "10,00 €" not in html

        user.show_notes = user.show_prices = True
        user.save()
        html = client.get(reverse("profile_series", args=[user.username, entry.pk])).content.decode()
        assert "nota secreta" in html and "10,00 €" in html

    def test_private_hidden_even_from_friends(self, client, user, other):
        user.visibility = "private"
        user.save()
        Friendship.objects.create(from_user=user, to_user=other, status=Friendship.Status.ACCEPTED)
        client.force_login(other)
        assert not client.get(reverse("profile", args=[user.username])).context["can_view"]

    def test_public_visible_to_anonymous(self, client, user):
        user.visibility = "public"
        user.save()
        assert client.get(reverse("profile", args=[user.username])).context["can_view"]
