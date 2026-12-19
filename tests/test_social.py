import pytest
from django.urls import reverse

from collection.models import Review, Series, UserSeries, Volume
from social.activity import friends_activity
from social.models import Friendship

pytestmark = pytest.mark.django_db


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


pytestmark = pytest.mark.django_db


class TestAffinity:
    def test_similar_collections_score_higher_and_suggest_favourites(self, client, user, other, django_user_model):
        from social.affinity import affinity
        from social.models import Friendship

        def own(u, title, author="", status="in_progress"):
            s = Series.objects.get_or_create(title=title, defaults={"author": author})[0]
            return UserSeries.objects.create(user=u, series=s, status=status)

        for t, a in (("Monster", "Naoki Urasawa"), ("Pluto", "Naoki Urasawa"), ("Berserk", "Kentaro Miura")):
            own(user, t, a)
            own(other, t, a)
        own(other, "Vagabond", "Takehiko Inoue", status="completed")
        Review.objects.create(user=other, series=Series.objects.get(title="Vagabond"), rating=5)
        stranger = django_user_model.objects.create_user("sanji-test", password="x-pass-1234")
        own(stranger, "Chi", "Konami Kanata")

        close, far = affinity(user, other), affinity(user, stranger)
        assert close.percent > far.percent and far.percent == 0
        assert close.common_series == 3 and "Naoki Urasawa" in close.common_authors
        assert [s.title for s, _ in close.suggestions] == ["Vagabond"]

        Friendship.objects.create(from_user=user, to_user=other, status=Friendship.Status.ACCEPTED)
        client.force_login(user)
        html = client.get(reverse("profile", args=[other.username])).content.decode()
        assert f"{close.percent} %" in html and "te recomienda" in html
