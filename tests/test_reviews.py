import pytest
from django.urls import reverse

from collection.models import Review

pytestmark = pytest.mark.django_db


def test_reviews(client, user, other, berserk):
    client.force_login(user)
    client.post(reverse("review_save", args=[berserk.pk]), {"rating": "5", "text": "Obra maestra"})
    client.post(reverse("review_save", args=[berserk.pk]), {"rating": "9"})  # invalid, ignored
    assert Review.objects.get().rating == 5
    client.force_login(other)
    html = client.get(reverse("catalog_series", args=[berserk.pk])).content.decode()
    assert "Obra maestra" in html and "★ 5,0" in html  # Spanish decimal comma
