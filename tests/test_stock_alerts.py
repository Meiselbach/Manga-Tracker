import pytest

from collection.models import CatalogVolume, Series, UserSeries

pytestmark = pytest.mark.django_db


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
