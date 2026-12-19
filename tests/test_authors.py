from datetime import timedelta

import pytest
from django.urls import reverse

from collection.models import CatalogVolume, Series, UserSeries

pytestmark = pytest.mark.django_db


def test_author_page(client, user, berserk):
    Series.objects.create(title="Gigantomaquia", author="Kentaro Miura")
    Series.objects.create(title="Otra", author="Kentaro Miurami")
    client.force_login(user)
    titles = [s.title for s in client.get(reverse("author", args=["Kentaro Miura"])).context["series"]]
    assert titles == ["Berserk", "Gigantomaquia"]


pytestmark = pytest.mark.django_db


class TestFollowAuthors:
    def test_follow_and_get_notified_of_new_releases_only(self, client, user, other):
        from datetime import date

        from collection.models import AuthorFollow, Notification
        from collection.notify import notify_followed_authors

        client.force_login(user)
        Series.objects.create(title="Goodnight Punpun", author="Inio Asano")
        client.post(reverse("author_follow", args=["Inio Asano"]))
        assert AuthorFollow.objects.filter(user=user, key="inio asano").exists()
        assert "Siguiendo" in client.get(reverse("author", args=["Inio Asano"])).content.decode()

        new = Series.objects.create(title="Dead Dead Demon's Dededede Destruction", author="Inio Asano, otro")
        owned = Series.objects.get(title="Goodnight Punpun")
        UserSeries.objects.create(user=user, series=owned)  # already has it: normal notices cover it
        recent = CatalogVolume.objects.create(series=new, number=1, title="DDDD 1", source="t", source_id="1", release_date=date.today())
        old = CatalogVolume.objects.create(series=new, number=2, title="DDDD 2", source="t", source_id="2", release_date=date.today() - timedelta(days=400))
        mine = CatalogVolume.objects.create(series=owned, number=5, title="Punpun 5", source="t", source_id="3", release_date=date.today())
        assert notify_followed_authors([recent.pk, old.pk, mine.pk]) == 1
        n = Notification.objects.get(user=user)
        assert n.volume == recent and n.kind == "new_by_author"
        assert "que sigues" in client.get(reverse("notifications")).content.decode()

        client.post(reverse("author_follow", args=["Inio Asano"]))  # toggle off
        assert not AuthorFollow.objects.filter(user=user).exists()
