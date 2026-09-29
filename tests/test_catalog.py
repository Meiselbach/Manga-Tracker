from decimal import Decimal

import pytest
from django.urls import reverse

from collection.catalog.base import Product, ingest, isbn13, split_title
from collection.catalog.shopify import MilkyWay
from collection.models import CatalogVolume, Publisher, Series, UserSeries


class TestSplitTitle:
    @pytest.mark.parametrize(
        "title, expected",
        [
            ("Witch Watch, Vol. 14", ("Witch Watch", 14, "")),
            ("Atelier of Witch Hat, Vol. 9 (Edición especial)", ("Atelier of Witch Hat", 9, "Edición especial")),
            ("Atelier of Witch Hat (Edición Grimorio), Vol. 4", ("Atelier of Witch Hat (Edición Grimorio)", 4, "")),
            ("Q [KÛ], Vol. 3", ("Q [KÛ]", 3, "")),
            ("CHAINSAW MAN 23", ("CHAINSAW MAN", 23, "")),
            ("Berserk nº 41", ("Berserk", 41, "")),
            ("Perfect Propose", ("Perfect Propose", None, "")),
        ],
    )
    def test_titles(self, title, expected):
        assert split_title(title) == expected

    def test_trailing_number_can_be_disabled(self):
        assert split_title("Mob Psycho 100", trailing_number=False) == ("Mob Psycho 100", None, "")

    def test_isbn(self):
        assert isbn13("978-84-1334-133-0") == "9788413341330"
        assert isbn13("12345") == ""


def shopify_item(pid, title, tags, sku="9788417373337"):
    return {
        "id": pid,
        "title": title,
        "handle": title.lower().replace(" ", "-").replace(",", "").replace(".", ""),
        "tags": tags,
        "published_at": "2024-05-01T10:00:00+02:00",
        "images": [{"src": f"https://cdn.shopify.com/s/files/{pid}.jpg?v=1"}],
        "variants": [{"price": "9.00", "sku": sku}],
    }


class TestShopifyMapping:
    def test_product_fields_and_authors(self):
        src = MilkyWay()
        raw = [
            shopify_item(1, "Beastars, Vol. 1", ["Beastars", "Paru Itagaki", "Shonen"]),
            shopify_item(2, "Beast Complex, Vol. 1", ["Beast Complex", "Paru Itagaki", "Seinen"]),
            shopify_item(3, "Midnight Rain", ["BL", "CTK", "Tomos únicos", "Yaoi"]),
        ]
        parsed = [(item, src.to_product(item)) for item in raw]
        src.assign_authors(parsed)
        beastars = parsed[0][1]
        assert (beastars.series_title, beastars.number, beastars.price) == ("Beastars", 1, Decimal("9.00"))
        assert beastars.isbn == "9788417373337"
        assert beastars.shop_url == "https://www.milkywayediciones.com/products/beastars-vol-1"
        assert beastars.authors == ["Paru Itagaki"]  # shared by two series → a person
        assert beastars.demographic == "Shonen"
        single = parsed[2][1]
        assert single.single_volume and single.number == 1


class FakeHttp:
    def __init__(self, pages):
        self.pages, self.requests = pages, 0

    def get(self, url, **kw):
        self.requests += 1
        return self.pages[url]


@pytest.mark.django_db
def test_milkyway_reads_author_from_product_page_once_per_series():
    src = MilkyWay()
    raw = [shopify_item(1, "Kasane, Vol. 1", ["Kasane", "Seinen"]), shopify_item(2, "Kasane, Vol. 2", ["Kasane"])]
    parsed = [(item, src.to_product(item)) for item in raw]
    src.assign_authors(parsed)
    page = '<div class="product-main__author"> <a href="#"><h3>Daruma Matsuura</h3></a> </div>'
    http = FakeHttp({"https://www.milkywayediciones.com/products/kasane-vol-1": page})
    src.authors_from_pages(http, parsed)
    assert http.requests == 1
    assert [p.authors for _, p in parsed] == [["Daruma Matsuura"], ["Daruma Matsuura"]]


def product(pid, series, number, **kw):
    return Product(source_id=str(pid), title=f"{series}, Vol. {number}", series_title=series, number=number, **kw)


@pytest.mark.django_db
class TestIngest:
    def test_creates_series_and_volumes_idempotently(self):
        items = [
            product(1, "Blue Period", 1, cover_url="https://x/1.jpg", price=Decimal("9")),
            product(2, "Blue Period", 2),
        ]
        stats = ingest(MilkyWay(), items)
        assert (stats.series_created, stats.volumes_created) == (1, 2)
        series = Series.objects.get(title="Blue Period")
        assert series.total_volumes == 2 and series.cover_url == "https://x/1.jpg"
        assert series.publisher.website == MilkyWay.website

        again = ingest(MilkyWay(), items)
        assert (again.series_created, again.volumes_created, again.volumes_updated) == (0, 0, 0)
        assert CatalogVolume.objects.count() == 2

    def test_links_collector_series_by_alias_and_typo(self, user):
        mw = Publisher.objects.create(name="Milky Way")
        typo = Series.objects.create(title="Hapiness", publisher=mw, total_volumes=10, created_by=user)
        japanese = Series.objects.create(title="Kaoru hana wa rin to saku", publisher=mw, created_by=user)
        UserSeries.objects.create(user=user, series=typo)
        ingest(
            MilkyWay(),
            [
                product(1, "Happiness", 1),
                product(2, "La nobleza de las flores", 1, aliases=["Kaoru hana wa rin to saku"]),
            ],
        )
        typo.refresh_from_db()
        japanese.refresh_from_db()
        assert typo.title == "Happiness" and typo.catalog_volumes.count() == 1
        assert typo.total_volumes == 10  # never lowered by a partial catalogue
        assert japanese.title == "La nobleza de las flores"
        assert Series.objects.count() == 2

    def test_does_not_merge_different_series(self, user):
        mw = Publisher.objects.create(name="Milky Way")
        Series.objects.create(title="Innocent", publisher=mw, created_by=user)
        ingest(MilkyWay(), [product(1, "Innocent Rouge", 1)])
        assert Series.objects.filter(publisher=mw).count() == 2


@pytest.mark.django_db
def test_catalog_pages(client, user):
    ingest(MilkyWay(), [product(1, "Blue Period", 1, shop_url="https://shop/bp-1", price=Decimal("9"))])
    client.force_login(user)
    resp = client.get(reverse("catalog") + "?q=blue")
    assert resp.status_code == 200 and "Blue Period" in resp.content.decode()
    series = Series.objects.get()
    html = client.get(reverse("catalog_series", args=[series.pk])).content.decode()
    assert "https://shop/bp-1" in html
    form = client.get(reverse("series_add") + f"?series={series.pk}")
    assert form.context["form"].initial["price_per_volume"] == Decimal("9")
