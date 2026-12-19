from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from django.urls import reverse
from openpyxl import Workbook

from collection.importer import WorkbookError, apply_import, format_spec, guess_volumes, parse_spec, parse_workbook
from collection.models import Language, UserSeries
from collection.stats import collection_stats, summarize, user_collection

REAL_EXCEL = Path.home() / "Downloads" / "Mangas (1).xlsx"


HEADER = ["MANGA", "MANGAKA", "EDITORIAL", "ESTADO", "TOMOS", "TOTAL", "FALTAN", "€/V", "€T", "COMENTARIOS", "LEIDOS"]


def workbook(*rows):
    wb = Workbook()
    ws = wb.active
    ws.append(HEADER)
    for row in rows:
        ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


class TestSpecs:
    def test_parse_ranges_and_singles(self):
        assert parse_spec("1-3, 5, 7 - 8") == [1, 2, 3, 5, 7, 8]

    def test_parse_empty(self):
        assert parse_spec("  ") == []

    def test_parse_rejects_garbage(self):
        with pytest.raises(ValueError):
            parse_spec("uno")

    def test_format_round_trip(self):
        assert format_spec([1, 2, 3, 5, 7, 8, 9]) == "1-3, 5, 7-9"
        assert parse_spec(format_spec([2, 4, 5])) == [2, 4, 5]


class TestGuessVolumes:
    def test_plain_count(self):
        assert guess_volumes(16, 20, "", 3) == ("1-16", "1-3", [])

    def test_missing_two_consistent(self):
        owned, _, warnings = guess_volumes(15, 17, "falta 11 y 14", 0)
        assert owned == "1-10, 12-13, 15-17"
        assert warnings == []

    def test_missing_first_inconsistent_keeps_count_and_warns(self):
        owned, _, warnings = guess_volumes(6, 8, "Falta el 1", 6)
        assert owned == "2-7"
        assert warnings

    def test_missing_impossible_trusts_numbers(self):
        owned, _, warnings = guess_volumes(17, 17, "Falta el 8", 0)
        assert owned == "1-17"
        assert warnings

    def test_have_specific_volume(self):
        owned, _, warnings = guess_volumes(1, 18, "tengo el 4", 0)
        assert owned == "4"
        assert warnings == []

    def test_read_capped_to_owned(self):
        _, read, warnings = guess_volumes(1, 1, "", 11)
        assert read == "1"
        assert warnings


class TestParseWorkbook:
    def test_rows_statuses_and_languages(self):
        rows = parse_workbook(
            workbook(
                ["Berserk ", "Kentaro Miura", "Panini", "EN PROCESO", 16, 20, 4, 15.3, 244.8, None, 0],
                ["Bleach Extreme (DE)", "Tite Kubo", "Tokyopop", "DROPEADO", 1, 26, 25, 9.99, 9.99, None, 0],
                [None, None, None, None, None, None, 0, None, 0, None, None],
                ["Musculman (JP)", None, "Shueisha", "DROPEADO", 1, None, None, 7.5, 7.5, None, None],
            )
        )
        assert [r.title for r in rows] == ["Berserk", "Bleach Extreme", "Musculman"]
        assert rows[0].status == UserSeries.Status.IN_PROGRESS
        assert rows[0].price == "15.30"
        assert rows[1].language == Language.DE
        assert rows[2].language == Language.JA
        assert rows[2].total is None

    def test_rejects_non_excel(self):
        with pytest.raises(WorkbookError):
            parse_workbook(BytesIO(b"not a spreadsheet"))

    def test_rejects_missing_header(self):
        wb = Workbook()
        wb.active.append(["foo", "bar"])
        buf = BytesIO()
        wb.save(buf)
        buf.seek(0)
        with pytest.raises(WorkbookError):
            parse_workbook(buf)


@pytest.mark.django_db
class TestApplyImport:
    def test_creates_entries_and_matches_excel_math(self, user):
        rows = parse_workbook(
            workbook(
                ["Berserk", "Kentaro Miura", "Panini", "EN PROCESO", 16, 20, 4, 15.3, 244.8, None, 0],
                ["Call of the Night", "Kotoyama", "Ivrea ", "EMISION", 15, 17, 2, 7.6, 114, "falta 11 y 14", 0],
                ["Frieren", "Yamada, Abe", "Norma Editorial", "DROPEADO", 2, 4, 2, 8.55, 17.1, None, 1],
            )
        )
        created, updated = apply_import(user, [r.to_dict() for r in rows])
        assert (created, updated) == (3, 0)

        stats = collection_stats([summarize(e) for e in user_collection(user)])
        assert stats.volumes_owned == 33
        assert stats.missing_total == 8
        assert stats.missing_wanted == 6  # dropped series don't count, like «FALTAN QUIERO»
        assert stats.cost_to_finish == Decimal("15.30") * 4 + Decimal("7.60") * 2
        assert stats.total_value == Decimal("244.80") + Decimal("114.00") + Decimal("17.10")

    def test_reimport_updates_instead_of_duplicating(self, user):
        rows = [r.to_dict() for r in parse_workbook(workbook(["Monster", "Urasawa", "Planeta", "EN PROCESO", 2, 9]))]
        apply_import(user, rows)
        rows[0]["owned_spec"] = "1-3"
        assert apply_import(user, rows) == (0, 1)
        entry = UserSeries.objects.get(user=user)
        assert summarize(entry).owned_count == 3


@pytest.mark.django_db
@pytest.mark.skipif(not REAL_EXCEL.exists(), reason="personal Excel not available")
def test_real_excel_matches_its_own_totals(user):
    rows = parse_workbook(REAL_EXCEL.open("rb"))
    apply_import(user, [r.to_dict() for r in rows])
    stats = collection_stats([summarize(e) for e in user_collection(user)])
    assert stats.series_count == 102
    assert stats.volumes_owned == 314  # TOTAL MANGAS
    assert stats.total_value == Decimal("3183.71")  # TOTAL DINERO
    assert stats.missing_wanted == 27  # FALTAN QUIERO
    assert stats.cost_to_finish == Decimal("285.90")  # DINERO PARA ACABAR


pytestmark = pytest.mark.django_db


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
