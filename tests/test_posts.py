import pytest
from django.urls import reverse

from collection.models import Series, UserSeries

pytestmark = pytest.mark.django_db


class TestPurchasePosts:
    def photo(self, size=(2400, 1800), exif=True):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        img = Image.new("RGB", size, (200, 30, 30))
        out = io.BytesIO()
        kwargs = {}
        if exif:
            ex = Image.Exif()
            ex[0x010F] = "SecretCam"  # Make
            kwargs["exif"] = ex.tobytes()
        img.save(out, "JPEG", **kwargs)
        return SimpleUploadedFile("compra.jpg", out.getvalue(), content_type="image/jpeg")

    def test_upload_is_resized_without_exif_and_respects_privacy(self, client, user, other, settings, tmp_path):
        from PIL import Image

        from social.models import Friendship, PostLike, PurchasePost

        settings.MEDIA_ROOT = tmp_path
        series = Series.objects.create(title="Chainsaw Man")
        UserSeries.objects.create(user=user, series=series)
        client.force_login(user)
        client.post(reverse("post_create"), {"image": self.photo(), "caption": "¡Por fin!", "series": series.pk})
        post = PurchasePost.objects.get()
        assert post.series == series and post.caption == "¡Por fin!"
        with Image.open(post.image.path) as img:
            assert max(img.size) == 1600 and not img.getexif()

        # Visibility follows the collection's privacy: friends only by default.
        client.force_login(other)
        assert "¡Por fin!" not in client.get(reverse("friends")).content.decode()
        Friendship.objects.create(from_user=user, to_user=other, status=Friendship.Status.ACCEPTED)
        assert "¡Por fin!" in client.get(reverse("friends")).content.decode()
        client.post(reverse("post_like", args=[post.pk]))
        assert PostLike.objects.filter(post=post, user=other).exists()
        client.post(reverse("post_delete", args=[post.pk]))  # not theirs
        assert PurchasePost.objects.exists()

        client.force_login(user)
        assert "¡Por fin!" in client.get(reverse("profile", args=[user.username])).content.decode()
        client.post(reverse("post_delete", args=[post.pk]))
        assert not PurchasePost.objects.exists()

    def test_rejects_non_images(self, client, user, settings, tmp_path):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from social.models import PurchasePost

        settings.MEDIA_ROOT = tmp_path
        client.force_login(user)
        client.post(reverse("post_create"), {"image": SimpleUploadedFile("x.jpg", b"<script>", content_type="image/jpeg")})
        assert not PurchasePost.objects.exists()
