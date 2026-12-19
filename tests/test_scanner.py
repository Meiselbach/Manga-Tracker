import urllib.error
from decimal import Decimal

import pytest
from django.urls import reverse

from collection import isbn_sources
from collection.models import CatalogVolume, Series, UserSeries

pytestmark = pytest.mark.django_db


class TestScanner:
    def test_lookup_and_add(self, client, user, berserk):
        client.force_login(user)
        resp = client.get(reverse("isbn_lookup"), {"isbn": "978-84-1111-111-2"})
        assert resp.context["vol"].number == 2 and not resp.context["owned"]
        vol = resp.context["vol"]
        client.post(reverse("isbn_add"), {"volume": vol.pk, "paid_pvp": "1"})
        entry = UserSeries.objects.get(user=user, series=berserk)
        v = entry.volumes.get(number=2)
        assert v.owned and v.price_paid == Decimal("9.95")
        assert client.get(reverse("isbn_lookup"), {"isbn": "9788411111112"}).context["owned"]

    def test_unknown_and_invalid(self, client, user):
        client.force_login(user)
        assert client.get(reverse("isbn_lookup"), {"isbn": "123"}).context["valid"] is False
        assert client.get(reverse("isbn_lookup"), {"isbn": "9788400000000"}).context["vol"] is None


pytestmark = pytest.mark.django_db


ISBN = "9788467999999"


def fake_api(google=None, openlibrary=None):
    def get_json(url):
        if "googleapis" in url:
            if google is None:
                raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
            return google
        return openlibrary or {}

    return get_json


GOOGLE_HIT = {
    "items": [
        {
            "volumeInfo": {
                "title": "Frieren 16",
                "authors": ["Kanehito Yamada", "Tsukasa Abe"],
                "publisher": "Norma Editorial",
                "publishedDate": "2026-11-05",
                "imageLinks": {"thumbnail": "http://books.google.com/books/content?id=x&zoom=1&edge=curl"},
            }
        }
    ]
}


class TestUnknownIsbn:
    def test_google_books_guess_is_split_into_series_and_number(self, monkeypatch):
        monkeypatch.setattr(isbn_sources, "_get_json", fake_api(google=GOOGLE_HIT))
        guess = isbn_sources.lookup_isbn(ISBN)
        assert (guess["series_title"], guess["number"], guess["year"]) == ("Frieren", 16, 2026)
        assert guess["author"] == "Kanehito Yamada, Tsukasa Abe" and guess["publisher"] == "Norma Editorial"
        assert guess["cover_url"].startswith("https://") and "edge=curl" not in guess["cover_url"]

    def test_falls_back_to_open_library_when_google_fails(self, monkeypatch):
        ol = {f"ISBN:{ISBN}": {"title": "Dandadan 10", "publishers": [{"name": "Norma"}], "publish_date": "2026"}}
        monkeypatch.setattr(isbn_sources, "_get_json", fake_api(google=None, openlibrary=ol))
        guess = isbn_sources.lookup_isbn(ISBN)
        assert (guess["series_title"], guess["number"], guess["source"]) == ("Dandadan", 10, "Open Library")

    def test_nothing_found_gives_empty_form(self, monkeypatch, client, user):
        monkeypatch.setattr(isbn_sources, "_get_json", fake_api(google={"totalItems": 0}))
        client.force_login(user)
        html = client.get(reverse("isbn_lookup"), {"isbn": ISBN}).content.decode()
        assert "No lo conozco todavía" in html and 'name="series_title" value=""' in html

    def test_scanner_shows_prefilled_form(self, monkeypatch, client, user):
        monkeypatch.setattr(isbn_sources, "_get_json", fake_api(google=GOOGLE_HIT))
        client.force_login(user)
        html = client.get(reverse("isbn_lookup"), {"isbn": ISBN}).content.decode()
        assert "Lo he encontrado en Google Books" in html and 'value="Frieren"' in html

    def test_confirming_adds_to_catalogue_and_collection(self, client, user, other):
        client.force_login(user)
        data = {"isbn": ISBN, "series_title": "Frieren", "number": 16, "publisher": "Norma Editorial", "price": "9.00", "paid_pvp": "1"}
        client.post(reverse("isbn_create"), data)
        vol = CatalogVolume.objects.get(isbn=ISBN)
        assert (vol.series.title, vol.number, vol.source) == ("Frieren", 16, "user")
        entry = UserSeries.objects.get(user=user, series=vol.series)
        assert entry.volumes.get(number=16).price_paid == 9

        # The next person who scans it finds it in the catalogue; no duplicate series either.
        client.force_login(other)
        assert "Añadir a mi colección" in client.get(reverse("isbn_lookup"), {"isbn": ISBN}).content.decode()
        client.post(reverse("isbn_create"), data)
        assert CatalogVolume.objects.filter(isbn=ISBN).count() == 1 and Series.objects.filter(title="Frieren").count() == 1

    def test_rejects_bad_isbn_and_non_https_cover(self, client, user):
        client.force_login(user)
        client.post(reverse("isbn_create"), {"isbn": "123", "series_title": "X"})
        assert not CatalogVolume.objects.exists()
        client.post(reverse("isbn_create"), {"isbn": ISBN, "series_title": "X", "cover_url": "http://evil.example/x.jpg"})
        assert CatalogVolume.objects.get(isbn=ISBN).cover_url == ""
