import pytest
from django.urls import reverse

from collection.models import CatalogVolume, Series, UserSeries

pytestmark = pytest.mark.django_db


class TestGems:
    def test_mark_gem_with_photo_and_sold_out_in_time(self, client, user, other, settings, tmp_path):
        import io
        from datetime import date, timedelta

        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.utils import timezone
        from PIL import Image

        from collection.models import Volume

        settings.MEDIA_ROOT = tmp_path
        series = Series.objects.create(title="Berserk", total_volumes=3)
        entry = UserSeries.objects.create(user=user, series=series)
        Volume.objects.create(user_series=entry, number=2, owned=True, acquired_on=date(2025, 1, 5))
        CatalogVolume.objects.create(series=series, number=2, title="Berserk 2", source="t", source_id="2", available=False, available_changed_at=timezone.now() - timedelta(days=30))
        buf = io.BytesIO()
        Image.new("RGB", (800, 1200), "white").save(buf, "JPEG")
        client.force_login(user)
        client.post(reverse("volume_edit", args=[entry.pk, 1]), {"owned": "on", "gem": "first_edition", "comment": "", "gem_photo": SimpleUploadedFile("c.jpg", buf.getvalue(), content_type="image/jpeg")})
        vol = Volume.objects.get(user_series=entry, number=1)
        assert vol.gem == "first_edition" and vol.gem_photo

        html = client.get(reverse("gems", args=[user.username])).content.decode()
        assert "Primera edición" in html and "Con foto" in html and "Lo pillaste a tiempo" in html and "Berserk 2" in html

        # Privacy: friends-only collection is hidden from strangers.
        client.force_login(other)
        assert client.get(reverse("gems", args=[user.username])).status_code == 404
