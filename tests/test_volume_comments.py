import pytest
from django.urls import reverse

from collection.models import Series, UserSeries

pytestmark = pytest.mark.django_db


class TestVolumeComments:
    def test_comment_only_after_reading_and_hidden_until_you_read_it(self, client, user, other):
        from collection.models import Volume, VolumeComment

        series = Series.objects.create(title="Monster", total_volumes=9)
        mine = UserSeries.objects.create(user=user, series=series)
        Volume.objects.create(user_series=mine, number=1, owned=True, read=True)
        theirs = UserSeries.objects.create(user=other, series=series)
        Volume.objects.create(user_series=theirs, number=1, owned=True, read=False)
        url = reverse("volume_comment", args=[series.pk])

        client.force_login(user)
        client.post(url, {"number": 2, "text": "Spoiler del 2"})  # hasn't read vol. 2
        assert not VolumeComment.objects.exists()
        client.post(url, {"number": 1, "rating": "5", "text": "El doctor Tenma..."})
        assert VolumeComment.objects.get().rating == 5
        assert "El doctor Tenma" in client.get(reverse("series_detail", args=[mine.pk])).content.decode()

        client.force_login(other)  # owns vol. 1 but hasn't read it
        html = client.get(reverse("series_detail", args=[theirs.pk])).content.decode()
        assert "El doctor Tenma" not in html and "Léelo para ver" in html
        Volume.objects.filter(user_series=theirs, number=1).update(read=True)
        assert "El doctor Tenma" in client.get(reverse("series_detail", args=[theirs.pk])).content.decode()
