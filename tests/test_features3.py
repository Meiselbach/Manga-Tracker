import urllib.error

import pytest
from django.core.cache import cache
from django.urls import reverse

from collection import isbn_sources
from collection.models import CatalogVolume, Series, UserSeries

pytestmark = pytest.mark.django_db

ISBN = "9788467999999"


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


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


class TestGiftList:
    def test_share_reserve_and_owner_never_sees_it(self, client, user, other):
        from collection.models import Wish

        series = Series.objects.create(title="Monster")
        wish = Wish.objects.create(user=user, series=series, number=3)
        client.force_login(user)
        assert reverse("gift_list", args=["x"]) not in client.get(reverse("wishlist")).content.decode()
        client.post(reverse("wishlist_share"))
        user.refresh_from_db()
        token = user.wishlist_token
        assert len(token) >= 16 and token in client.get(reverse("wishlist")).content.decode()

        # A relative without an account reserves the volume.
        client.logout()
        page = client.get(reverse("gift_list", args=[token]))
        assert page.status_code == 200 and "Monster 3" in page.content.decode()
        client.post(reverse("gift_reserve", args=[token, wish.pk]), {"name": "Tía Ana"})
        wish.refresh_from_db()
        assert wish.reserved_by == "Tía Ana"
        assert "Lo regalas tú" in client.get(reverse("gift_list", args=[token])).content.decode()

        # Someone else can't take it or undo it.
        other_visitor = type(client)()
        other_visitor.post(reverse("gift_reserve", args=[token, wish.pk]), {"undo": "1"})
        wish.refresh_from_db()
        assert wish.reserved_by == "Tía Ana"

        # The owner is sent to their normal wishlist, which doesn't mention the reservation.
        client.force_login(user)
        resp = client.get(reverse("gift_list", args=[token]))
        assert resp.status_code == 302
        assert "Tía Ana" not in client.get(reverse("wishlist")).content.decode()

        # Turning sharing off kills the link and clears reservations.
        client.post(reverse("wishlist_share"), {"off": "1"})
        client.logout()
        assert client.get(reverse("gift_list", args=[token])).status_code == 404
        wish.refresh_from_db()
        assert wish.reserved_key == ""

    def test_unknown_token_is_404(self, client):
        assert client.get(reverse("gift_list", args=["nope"])).status_code == 404


def test_donation_link_only_when_configured(client, settings):
    assert "Invítame a un tomo" not in client.get("/").content.decode()
    settings.DONATION_URL = "https://ko-fi.com/ejemplo"
    assert "https://ko-fi.com/ejemplo" in client.get("/").content.decode()


class TestCsvImport:
    def upload(self, client, name, content: bytes):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return client.post(reverse("import_upload"), {"file": SimpleUploadedFile(name, content, content_type="text/csv")})

    def test_excel_style_csv_with_semicolons_and_accents(self, client, user):
        client.force_login(user)
        csv_text = "MANGA;MANGAKA;EDITORIAL;ESTADO;TOMOS;TOTAL;€/V;COMENTARIOS;LEIDOS\nPisadas en la Nieve;Ichigo Takano;Kibook;COMPLETADO;1;1;24,95;;1\nBerserk;Kentaro Miura;Panini;EN PROCESO;16;42;8;falta 11 y 14;10\n"
        resp = self.upload(client, "coleccion.csv", csv_text.encode("cp1252"))
        assert resp.status_code == 302
        rows = client.session["import_rows"]
        assert [r["title"] for r in rows] == ["Pisadas en la Nieve", "Berserk"]
        berserk = rows[1]
        assert "11" not in berserk["owned_spec"].split(",") and berserk["total"] == 42

    def test_round_trip_with_our_own_export(self, client, user):
        client.force_login(user)
        csv_text = "MANGA,MANGAKA,EDITORIAL,ESTADO,TOMOS,TOTAL,FALTAN,€/V,€T,LEIDOS,TOMOS QUE TENGO,NOTAS\nMonster,Naoki Urasawa,Planeta,EN PROCESO,3,9,6,9.95,29.85,1,\"2, 5, 7\",\n"
        self.upload(client, "mangashelf-luffy.csv", csv_text.encode("utf-8-sig"))
        row = client.session["import_rows"][0]
        assert row["owned_spec"] == "2, 5, 7" and row["read_spec"] == "2"


class TestAffinity:
    def test_similar_collections_score_higher_and_suggest_favourites(self, client, user, other, django_user_model):
        from collection.models import Review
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


class TestFollowAuthors:
    def test_follow_and_get_notified_of_new_releases_only(self, client, user, other):
        from datetime import date, timedelta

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


class TestBudget:
    def test_month_spending_upcoming_and_over_budget(self, client, user):
        from datetime import date, timedelta
        from decimal import Decimal

        from collection.budget import month_budget
        from collection.models import Volume

        today = date(2026, 10, 8)
        series = Series.objects.create(title="Frieren")
        entry = UserSeries.objects.create(user=user, series=series, price_per_volume=Decimal("9"))
        Volume.objects.create(user_series=entry, number=13, owned=True, price_paid=Decimal("8.50"), acquired_on=today)
        Volume.objects.create(user_series=entry, number=12, owned=True, acquired_on=date(2026, 9, 1))  # last month
        CatalogVolume.objects.create(series=series, number=14, title="Frieren 14", source="t", source_id="14", price=Decimal("9"), release_date=today + timedelta(days=5))
        CatalogVolume.objects.create(series=series, number=15, title="Frieren 15", source="t", source_id="15", price=Decimal("9"), release_date=date(2026, 11, 3))  # next month
        CatalogVolume.objects.create(series=series, number=13, title="Frieren 13", source="t", source_id="13", release_date=today + timedelta(days=1))  # already owned

        b = month_budget(user, today)
        assert (b.spent, b.bought, len(b.upcoming), b.upcoming_cost) == (Decimal("8.50"), 1, 1, Decimal("9"))
        assert b.budget is None and not b.over

        user.monthly_budget = Decimal("15")
        b = month_budget(user, today)
        assert b.left == Decimal("6.50") and b.over and b.month_name == "octubre"

        user.save()
        client.force_login(user)
        html = client.get(reverse("dashboard")).content.decode()
        assert "Gasto de" in html and "Presupuesto: 15,00 €" in html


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
        from datetime import datetime, timedelta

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


class TestStockAlerts:
    def shopify_item(self, pid, title, available):
        return {"id": pid, "title": title, "handle": f"h{pid}", "tags": [], "images": [], "published_at": "2026-01-10T00:00:00Z",
                "created_at": "2026-01-10T00:00:00Z", "variants": [{"price": "9.00", "sku": "", "available": available}]}

    def test_sold_out_and_restock_notify_people_who_still_want_it(self, user, other):
        from collection.catalog.base import ingest
        from collection.catalog.shopify import MilkyWay
        from collection.models import Notification, Volume, Wish
        from collection.notify import notify_stock_changes

        src = MilkyWay()
        first = [src.to_product(self.shopify_item(1, "Blue Period, Vol. 1", True)), src.to_product(self.shopify_item(2, "Blue Period, Vol. 2", True))]
        assert first[0].available is True
        ingest(src, first)
        series = Series.objects.get(title="Blue Period")
        UserSeries.objects.create(user=user, series=series)  # collecting, has neither → wants both
        owner = UserSeries.objects.create(user=other, series=series)
        Volume.objects.create(user_series=owner, number=2, owned=True)  # other already has vol. 2

        stats = ingest(src, [src.to_product(self.shopify_item(1, "Blue Period, Vol. 1", True)), src.to_product(self.shopify_item(2, "Blue Period, Vol. 2", False))])
        vol2 = CatalogVolume.objects.get(source_id="2")
        assert stats.sold_out_ids == [vol2.pk] and vol2.available is False and vol2.available_changed_at
        assert notify_stock_changes(stats.sold_out_ids, stats.restocked_ids) == 1
        assert Notification.objects.get().user == user

        Wish.objects.create(user=other, series=series, number=2)  # wishlist also counts (even if owned elsewhere)
        stats = ingest(src, [src.to_product(self.shopify_item(2, "Blue Period, Vol. 2", True))])
        assert stats.restocked_ids == [vol2.pk]
        notify_stock_changes(stats.sold_out_ids, stats.restocked_ids)
        assert set(Notification.objects.filter(kind="back_in_stock").values_list("user__username", flat=True)) == {user.username, other.username}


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


def test_month_review_summary_page_and_image(client, user):
    from datetime import date
    from decimal import Decimal

    from collection.features import month_summary
    from collection.models import Volume

    series = Series.objects.create(title="Monster", author="Naoki Urasawa", total_volumes=2)
    entry = UserSeries.objects.create(user=user, series=series, price_per_volume=Decimal("10"))
    Volume.objects.create(user_series=entry, number=1, owned=True, read=True, acquired_on=date(2026, 9, 3), read_on=date(2026, 9, 20), price_paid=Decimal("9.50"))
    Volume.objects.create(user_series=entry, number=2, owned=True, acquired_on=date(2026, 9, 25))
    other_series = Series.objects.create(title="Pluto")
    e2 = UserSeries.objects.create(user=user, series=other_series, price_per_volume=Decimal("8"))
    Volume.objects.create(user_series=e2, number=1, owned=True, acquired_on=date(2026, 8, 30))  # previous month

    s = month_summary(user, 2026, 9)
    assert (s["added"], s["read"], s["spent"], s["prev_spent"]) == (2, 1, Decimal("19.50"), Decimal("8"))
    assert [e.series.title for e in s["series_completed"]] == ["Monster"] and s["big_label"] == "SEP"

    client.force_login(user)
    assert "Septiembre 2026" in client.get(reverse("month_review_month", args=[2026, 9])).content.decode()
    assert client.get(reverse("month_review_image", args=[2026, 9])).content[:4] == b"\x89PNG"
    assert client.get(reverse("month_review_month", args=[2026, 13])).status_code == 404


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
