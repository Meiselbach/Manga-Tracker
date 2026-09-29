"""Parsers for each publisher, fed with trimmed copies of their real markup (no network)."""

from datetime import date
from decimal import Decimal

from collection.catalog.base import Product, split_title, tidy_title
from collection.catalog.ecc import ECC
from collection.catalog.ivrea import Ivrea
from collection.catalog.norma import NormaEditorial
from collection.catalog.prestashop import announced_total, merge_prefixed_series, original_image


class TestTitles:
    def test_tidy_shouted_titles(self):
        assert tidy_title("YUUAN NO KANATA : Tras la oscuridad VOL.2") == "Yuuan no Kanata: Tras la oscuridad Vol.2"
        assert tidy_title("ELDEN RING. LA SENDA") == "Elden Ring. La Senda"

    def test_editions_reprints_and_roman_numerals(self):
        assert split_title("Pisadas en la Nieve Ed.Limitada Tapa dura") == ("Pisadas en la Nieve", None, "Ed.Limitada Tapa dura")
        assert split_title("Antengai III Espiral de Recuerdos") == ("Antengai", 3, "")
        assert split_title("Dorohedoro núm. 01 (Quinta edición)") == ("Dorohedoro", 1, "")
        assert split_title("Akame ga Kill! Edición Coleccionista 1") == ("Akame ga Kill!", 1, "Edición Coleccionista")


class TestPrestaShop:
    def test_original_image_skips_padded_thumbnail(self):
        url = "https://kibookediciones.com/418-thickbox_default/ochikubimura.jpg"
        assert original_image(url) == "https://kibookediciones.com/img/p/4/1/8/418.jpg"

    def test_announced_total(self):
        assert announced_total("Serie de 5 tomos cerrada.") == 5
        assert announced_total("Serie cerrada de tres volúmenes.") == 3

    def test_prefixed_series_merge_only_when_numbers_do_not_collide(self):
        a = Product(source_id="1", title="", series_title="Distant Sky", number=1)
        b = Product(source_id="2", title="", series_title="Distant Sky: El cielo del abismo", number=2)
        c = Product(source_id="3", title="", series_title="Bibliomania", number=1, single_volume=True)
        d = Product(source_id="4", title="", series_title="Bibliomania Deluxe", number=1, single_volume=True)
        merge_prefixed_series([a, b, c, d])
        assert a.series_title == "Distant Sky: El cielo del abismo"
        assert c.series_title == "Bibliomania"  # one-shots are never merged


NORMA_LISTING = """
<div class="item"><div class="book-item"><div class="outer-cover"><a href="/ficha/manga/blue-exorcist/blue-exorcist-33">
<div class="position-relative"><img class="lazy cover" src="/images/album-nofoto.jpg" data-src="/upload/media/albumes/0001/46/thumb_1_albumes_medium.jpeg" alt="BLUE EXORCIST 33" /></div></a></div>
<a href="/ficha/manga/blue-exorcist/blue-exorcist-33" class="caption"><h2>BLUE EXORCIST 33</h2></a></div></div>
<div class="item"><div class="book-item"><div class="outer-cover"><a href="/ficha/manga/chainsaw-man-ed-catala/chainsaw-man-23-ed-catala">
<div class="position-relative"><img class="lazy cover" data-src="/upload/x_medium.jpeg" alt="" /></div></a></div>
<a href="/ficha/manga/chainsaw-man-ed-catala/chainsaw-man-23-ed-catala" class="caption"><h2>CHAINSAW MAN 23 (ED. CATALÀ)</h2></a></div></div>
"""


class TestNorma:
    def test_listing_and_details(self):
        src = NormaEditorial()
        items = src.parse_listing(NORMA_LISTING)
        assert [i["series"] for i in items] == ["blue-exorcist", "chainsaw-man-ed-catala"]
        details = {
            "@type": "Book",
            "isbn": "978-84-679-8270-1",
            "author": "Kazue Kato | Elden Ring™ (FromSoftware inc.)",
            "datePublished": "2026-09-04",
            "offers": {"price": "9.00"},
            "image": "https://www.normaeditorial.com/upload/big.jpeg",
        }
        p = src.to_product(items[0], details, None)
        assert (p.series_title, p.number, p.isbn, p.price) == ("Blue Exorcist", 33, "9788467982701", Decimal("9.00"))
        assert p.authors == ["Kazue Kato"]
        assert p.release_date == date(2026, 9, 4)
        assert p.shop_url == "https://www.normacomics.com/redirect-by-isbn?q=9788467982701"
        catalan = src.to_product(items[1], {}, None)
        assert catalan.series_title == "Chainsaw Man (Ed. Català)" and catalan.language == "ca"
        assert catalan.cover_url.endswith("x_big.jpeg")


IVREA_PAGE = """<html><head><title>Call of The Night &#8211; Editorial Ivrea</title></head><body>
<div>Author(s)</div><div>Kotoyama</div><div>Genre(s)</div><div>Manga Shonen</div>
<p>• NOMBRE ORIGINAL JAPONÉS: <b>YOFUKASHI NO UTA</b></p><p>• AUTOR: <b>KOTOYAMA</b></p>
<p>• DEMOGRAFÍA: <b>SHONEN</b></p><p>• ESTADO: <b>COMPLETA (20 TOMOS)</b></p>
<img src="https://www.editorialivrea.com/ESP/wp-content/uploads/photo-gallery/cotn/callofthenight01.jpg">
<img src="https://www.editorialivrea.com/ESP/wp-content/uploads/photo-gallery/cotn/callofthenight02.jpg">
</body></html>"""


class TestIvrea:
    def test_series_page(self):
        url = "https://www.editorialivrea.com/ESP/titulo/call-of-the-night/"
        products = Ivrea().parse_series(url, IVREA_PAGE)
        assert [p.number for p in products] == [1, 2]
        p = products[0]
        assert (p.series_title, p.authors, p.total, p.demographic) == ("Call of The Night", ["Kotoyama"], 20, "Shonen")
        assert p.original_title == "Yofukashi No Uta"
        assert p.shop_url == url

    def test_light_novels_are_skipped(self):
        page = IVREA_PAGE.replace("Manga Shonen", "Novela")
        assert Ivrea().parse_series("https://x/titulo/y/", page) == []


ECC_PAGE = """<ul><li> <div class="imgprod"><a href="../comic/dorohedoro-num-05-4488.html"><img src="../content/productos/4488/sobrecubierta_dorohedoro_5_web_76.jpg" width="76" alt=""/></a></div>
<span class="titprod"><a href="../comic/dorohedoro-num-05-4488.html">Dorohedoro núm. 05 de 23</a> </span>
<div class="infoprod"> <strong>GUIÓN:</strong> Q - Hayashida<br/> <strong>DIBUJO:</strong> Q - Hayashida<br/>
<strong>FORMATO:</strong> Rústica, 178 págs. Disponible el 08/05/2018<br/> </div> <div class="precio">9,95 €</div>
<div class="raya"></div> </li></ul>"""


class TestECC:
    def test_series_page(self):
        [p] = ECC().parse_series("https://www.ecceditorial.com/comics/dorohedoro-3661.html", ECC_PAGE)
        assert (p.series_title, p.number, p.total, p.price) == ("Dorohedoro", 5, 23, Decimal("9.95"))
        assert p.release_date == date(2018, 5, 8)
        assert p.authors == ["Q - Hayashida"]
        assert p.cover_url.endswith("_WEB_156.jpg")
        assert p.shop_url == "https://www.ecceditorial.com/comic/dorohedoro-num-05-4488.html"
