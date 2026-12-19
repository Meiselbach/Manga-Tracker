import pytest
from django.urls import reverse

from collection.models import Series

pytestmark = pytest.mark.django_db


class TestReadingClub:
    def make_pick(self, month, volumes=1):
        from social.models import ClubPick

        series = Series.objects.create(title="Pisadas en la Nieve", total_volumes=volumes)
        return ClubPick.objects.create(month=month, series=series)

    def test_only_short_reads_allowed(self):
        from datetime import date

        from django.core.exceptions import ValidationError

        pick = self.make_pick(date(2026, 10, 15), volumes=4)
        assert pick.month == date(2026, 10, 1)
        with pytest.raises(ValidationError):
            pick.full_clean()

    def test_join_finish_and_spoiler_free_chat(self, client, user, other, monkeypatch):
        from datetime import date

        from django.utils import timezone

        from social.models import ClubMessage

        pick = self.make_pick(date(2026, 10, 1))
        monkeypatch.setattr(timezone, "localdate", lambda: date(2026, 10, 10))
        client.force_login(user)
        assert "Pisadas en la Nieve" in client.get(reverse("club")).content.decode()
        client.post(reverse("club_join", args=[pick.pk]), {"action": "join"})
        client.post(reverse("club_join", args=[pick.pk]), {"action": "finished"})
        client.post(reverse("club_post", args=[pick.pk]), {"text": "¡Qué final!"})
        assert not ClubMessage.objects.exists()  # chat not open yet (opens in the last week)

        monkeypatch.setattr(timezone, "localdate", lambda: date(2026, 10, 27))
        client.post(reverse("club_post", args=[pick.pk]), {"text": "¡Qué final!"})
        assert ClubMessage.objects.count() == 1
        assert "¡Qué final!" in client.get(reverse("club")).content.decode()

        # Someone who hasn't finished can't read or write in the chat.
        client.force_login(other)
        client.post(reverse("club_join", args=[pick.pk]), {"action": "join"})
        html = client.get(reverse("club")).content.decode()
        assert "¡Qué final!" not in html and "solo entra quien ya lo ha terminado" in html
        client.post(reverse("club_post", args=[pick.pk]), {"text": "spoiler"})
        assert ClubMessage.objects.count() == 1
