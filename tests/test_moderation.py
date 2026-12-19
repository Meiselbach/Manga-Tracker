import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


class TestBlockAndReport:
    def test_block_hides_profile_ends_friendship_and_stops_requests(self, client, user, other):
        from social.models import Block, Friendship

        Friendship.objects.create(from_user=user, to_user=other, status=Friendship.Status.ACCEPTED)
        client.force_login(user)
        client.post(reverse("block_toggle", args=[other.username]))
        assert Block.objects.filter(user=user, blocked=other).exists()
        assert not Friendship.objects.exists()
        assert "Desbloquear" in client.get(reverse("profile", args=[other.username])).content.decode()

        client.force_login(other)
        assert client.get(reverse("profile", args=[user.username])).status_code == 404
        client.post(reverse("friend_request", args=[user.username]))
        assert not Friendship.objects.exists()
        assert user.username not in client.get(reverse("friends"), {"q": user.username[:3]}).content.decode()

        client.force_login(user)
        client.post(reverse("block_toggle", args=[other.username]))  # unblock
        assert not Block.objects.exists()

    def test_report_is_stored_for_staff(self, client, user, other):
        from social.models import Report

        client.force_login(user)
        assert client.get(reverse("report", args=[other.username])).status_code == 200
        client.post(reverse("report", args=[other.username]), {"reason": "spam", "what": "Perfil", "details": "Publicidad"})
        r = Report.objects.get()
        assert (r.reporter, r.target, r.reason, r.resolved) == (user, other, "spam", False)
