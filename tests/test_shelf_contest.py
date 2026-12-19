import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


class TestShelfOfTheMonth:
    def post(self, user, kind="shelf", when=None):
        from django.core.files.base import ContentFile

        from social.models import PurchasePost

        p = PurchasePost(user=user, kind=kind, caption=f"La de {user.username}")
        p.image.save("x.jpg", ContentFile(b"fake"), save=False)
        p.save()
        if when:
            PurchasePost.objects.filter(pk=p.pk).update(created_at=when)
        return p

    def test_vote_rules_and_last_month_winner(self, client, user, other, django_user_model, settings, tmp_path):
        from datetime import datetime

        from django.utils import timezone

        from social.models import ShelfVote
        from social.shelf_contest import previous_month, winner

        settings.MEDIA_ROOT = tmp_path
        third = django_user_model.objects.create_user("robin-test", password="x-pass-1234")
        for u in (user, other, third):
            u.visibility = "public"
            u.save()
        mine, theirs = self.post(user), self.post(other)
        private_user = django_user_model.objects.create_user("usopp-test", password="x-pass-1234", visibility="friends")
        self.post(private_user)  # not public: not in the contest
        self.post(third, kind="purchase")  # a purchase photo, not a shelf

        client.force_login(user)
        html = client.get(reverse("shelf_contest")).content.decode()
        assert "La de " + other.username in html and "usopp-test" not in html and "La de robin-test" not in html
        client.post(reverse("shelf_vote", args=[mine.pk]))  # own shelf
        assert not ShelfVote.objects.exists()
        client.post(reverse("shelf_vote", args=[theirs.pk]))
        assert ShelfVote.objects.get(user=user).post == theirs

        # One vote per month: voting another shelf moves it.
        client.force_login(third)
        client.post(reverse("shelf_vote", args=[theirs.pk]))
        client.post(reverse("shelf_vote", args=[mine.pk]))
        assert ShelfVote.objects.filter(user=third).count() == 1 and ShelfVote.objects.get(user=third).post == mine

        # Last month's winner is featured.
        last = previous_month(timezone.localdate())
        old = self.post(other, when=timezone.make_aware(datetime(last.year, last.month, 10)))
        ShelfVote.objects.create(user=user, post=old, month=last)
        assert winner(last) == old
        assert "Ganadora de" in client.get(reverse("shelf_contest")).content.decode()
