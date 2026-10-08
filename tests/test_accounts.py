import json
import re

import pytest
from django.core.cache import cache
from django.urls import reverse

from collection.models import CatalogVolume, Series, UserSeries, Volume
from pages.models import Feedback

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


def signup(client, **extra):
    data = {
        "username": "nami",
        "email": "nami@example.com",
        "password1": "un-tomo-mas-2026",
        "password2": "un-tomo-mas-2026",
        "accept_terms": "on",
        **extra,
    }
    return client.post(reverse("signup"), data)


class TestSignup:
    def test_requires_terms_and_unique_email(self, client, user):
        user.email = "taken@example.com"
        user.save()
        resp = signup(client, email="taken@example.com", accept_terms="")
        form = resp.context["form"]
        assert "email" in form.errors and "accept_terms" in form.errors

    def test_verification_link_confirms_email(self, client, mailoutbox, django_user_model):
        signup(client)
        link = re.search(r"http://testserver(\S+)", mailoutbox[0].body).group(1)
        client.get(link)
        assert django_user_model.objects.get(username="nami").email_verified

    def test_bad_verification_token(self, client):
        resp = client.get(reverse("verify_email", args=["nope"]))
        assert resp.status_code == 302


class TestLogin:
    def test_login_with_email(self, client, user):
        user.email = "luffy@example.com"
        user.save()
        resp = client.post(reverse("login"), {"username": "luffy@example.com", "password": "x-pass-1234"})
        assert resp.status_code == 302

    def test_lockout_after_five_failures(self, client, user):
        for _ in range(5):
            client.post(reverse("login"), {"username": "luffy", "password": "wrong"})
        resp = client.post(reverse("login"), {"username": "luffy", "password": "x-pass-1234"})
        assert resp.status_code == 429  # even the right password is refused while locked

    def test_password_reset_sends_email(self, client, user, mailoutbox):
        user.email = "luffy@example.com"
        user.save()
        client.post(reverse("password_reset"), {"email": "luffy@example.com"})
        assert len(mailoutbox) == 1 and "/cuenta/contrasena/nueva/" in mailoutbox[0].body


class TestYourData:
    def test_export_csv_and_json(self, client, user):
        series = Series.objects.create(title="Berserk", total_volumes=3)
        entry = UserSeries.objects.create(user=user, series=series, price_per_volume="10.00")
        Volume.objects.create(user_series=entry, number=1, owned=True, comment="firmado")
        client.force_login(user)
        csv_text = client.get(reverse("export_data", args=["csv"])).content.decode("utf-8-sig")
        assert csv_text.splitlines()[0].startswith("MANGA;MANGAKA") and "Berserk" in csv_text
        from io import BytesIO

        from openpyxl import load_workbook

        wb = load_workbook(BytesIO(client.get(reverse("export_data", args=["xlsx"])).content))
        assert wb.sheetnames == ["Colección", "Resumen", "Tomos"]
        assert wb["Colección"]["A2"].value == "Berserk" and wb["Colección"]["E2"].value == 1
        assert wb["Resumen"]["B1"].value.startswith("=SUM(")
        assert wb["Tomos"]["G2"].value == "firmado"
        data = json.loads(client.get(reverse("export_data", args=["json"])).content)
        assert data["collection"][0]["volumes"][0]["comment"] == "firmado"

    def test_delete_account_needs_password_and_confirmation(self, client, user, django_user_model):
        client.force_login(user)
        client.post(reverse("delete_account"), {"password": "wrong", "confirm": "BORRAR"})
        assert django_user_model.objects.filter(pk=user.pk).exists()
        client.post(reverse("delete_account"), {"password": "x-pass-1234", "confirm": "BORRAR"})
        assert not django_user_model.objects.filter(pk=user.pk).exists()


class TestPages:
    def test_legal_pages(self, client):
        for slug in ("aviso-legal", "privacidad", "cookies"):
            assert client.get(reverse("legal", args=[slug])).status_code == 200
        assert client.get("/legal/otra/").status_code == 404

    def test_custom_404(self, client):
        resp = client.get("/no-existe/")
        assert resp.status_code == 404 and "se ha perdido" in resp.content.decode()

    def test_feedback_and_honeypot(self, client, user):
        client.force_login(user)
        client.post(reverse("feedback"), {"kind": "wrong_data", "message": "El total está mal", "page_url": "/catalogo/1/"})
        client.post(reverse("feedback"), {"kind": "bug", "message": "spam", "website": "http://spam"})
        assert Feedback.objects.count() == 1 and Feedback.objects.get().user == user


def test_link_series_to_catalogue(client, user):
    mine = Series.objects.create(title="Shounen no abyss", created_by=user)
    target = Series.objects.create(title="Boy's Abyss", total_volumes=18)
    CatalogVolume.objects.create(series=target, number=1, title="Boy's Abyss, Vol. 1", source="t", source_id="1")
    entry = UserSeries.objects.create(user=user, series=mine)
    Volume.objects.create(user_series=entry, number=3, owned=True)
    client.force_login(user)
    assert target in client.get(reverse("series_link", args=[entry.pk]) + "?q=abyss").context["results"]
    client.post(reverse("series_link", args=[entry.pk]), {"target": target.pk})
    entry.refresh_from_db()
    assert entry.series == target and entry.volumes.get().number == 3
    assert not Series.objects.filter(pk=mine.pk).exists()  # private leftover removed


class TestAccentColor:
    def settings_data(self, user, color):
        return {"display_name": "", "bio": "", "email": user.email, "visibility": "friends", "accent_color": color}

    def test_exact_colour_is_used_with_readable_text_on_top(self):
        from accounts.theme import _rgb, accent_css, contrast

        for picked, text in (("#ffff00", "#0b0b0d"), ("#0a0a40", "#ffffff"), ("#8c2a3c", "#ffffff")):
            css = accent_css(picked)
            assert re.findall(r"--accent:(#[0-9a-f]{6})", css) == [picked] * 3  # light, system dark, forced dark
            assert f"--on-accent:{text}" in css
            assert contrast(_rgb(picked), _rgb(text)) >= 4.5
        assert accent_css("red; } body { display:none") == ""

    def test_settings_saves_colour_and_pages_use_it(self, client, user):
        client.force_login(user)
        assert "--accent:" not in client.get(reverse("dashboard")).content.decode()  # default blue comes from app.css
        client.post(reverse("settings"), self.settings_data(user, "#1F7A62"))
        user.refresh_from_db()
        assert user.accent_color == "#1f7a62"
        assert "--accent:#1f7a62" in client.get(reverse("dashboard")).content.decode()

    def test_picking_the_default_blue_clears_the_custom_colour(self, client, user):
        user.accent_color = "#8c2a3c"
        user.save()
        client.force_login(user)
        client.post(reverse("settings"), self.settings_data(user, "#2b4f8a"))
        user.refresh_from_db()
        assert user.accent_color == ""
