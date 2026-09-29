"""Collection metrics — the same numbers the original Excel computed, plus a few more."""

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from .models import UserSeries

ZERO = Decimal("0.00")


@dataclass
class SeriesSummary:
    entry: UserSeries
    owned_numbers: list[int]
    read_count: int
    value: Decimal

    @property
    def series(self):
        return self.entry.series

    @property
    def owned_count(self):
        return len(self.owned_numbers)

    @property
    def total(self):
        return self.entry.series.total_volumes

    @property
    def missing_numbers(self):
        if not self.total:
            return []
        owned = set(self.owned_numbers)
        return [n for n in range(1, self.total + 1) if n not in owned]

    @property
    def missing_count(self):
        return len(self.missing_numbers)

    @property
    def progress(self):
        """Owned / total as a 0–100 integer (None when the total is unknown)."""
        if not self.total:
            return None
        return min(100, round(100 * self.owned_count / self.total))

    @property
    def is_complete(self):
        return self.progress == 100

    @property
    def cost_to_finish(self):
        if not self.entry.is_wanted:
            return ZERO
        return self.entry.price_per_volume * self.missing_count


def summarize(entry: UserSeries) -> SeriesSummary:
    """Summarize one entry. Expects `entry.volumes` to be prefetched for list views."""
    owned_numbers, read_count, value = [], 0, ZERO
    for v in entry.volumes.all():
        if v.owned:
            owned_numbers.append(v.number)
            value += v.price_paid if v.price_paid is not None else entry.price_per_volume
        if v.read:
            read_count += 1
    return SeriesSummary(entry, sorted(owned_numbers), read_count, value)


@dataclass
class CollectionStats:
    series_count: int = 0
    volumes_owned: int = 0
    volumes_read: int = 0
    total_value: Decimal = ZERO
    missing_total: int = 0
    missing_wanted: int = 0
    cost_to_finish: Decimal = ZERO
    by_status: Counter = field(default_factory=Counter)
    by_publisher: Counter = field(default_factory=Counter)
    value_by_publisher: Counter = field(default_factory=Counter)
    by_author: Counter = field(default_factory=Counter)

    @property
    def avg_price(self):
        return (self.total_value / self.volumes_owned).quantize(Decimal("0.01")) if self.volumes_owned else ZERO

    @property
    def read_pct(self):
        return round(100 * self.volumes_read / self.volumes_owned) if self.volumes_owned else 0

    def status_rows(self):
        return [(value, label, self.by_status.get(value, 0)) for value, label in UserSeries.Status.choices]


def collection_stats(summaries: list[SeriesSummary]) -> CollectionStats:
    s = CollectionStats(series_count=len(summaries))
    for x in summaries:
        s.volumes_owned += x.owned_count
        s.volumes_read += x.read_count
        s.total_value += x.value
        s.missing_total += x.missing_count
        if x.entry.is_wanted:
            s.missing_wanted += x.missing_count
            s.cost_to_finish += x.cost_to_finish
        s.by_status[x.entry.status] += 1
        publisher = x.series.publisher.name if x.series.publisher else "Sin editorial"
        s.by_publisher[publisher] += x.owned_count
        s.value_by_publisher[publisher] += float(x.value)
        for author in (a.strip() for a in x.series.author.split(",")):
            if author:
                s.by_author[author] += x.owned_count
    return s


def user_collection(user):
    """All entries of a user with everything needed for summaries, in one round-trip per table."""
    return (
        UserSeries.objects.filter(user=user)
        .select_related("series", "series__publisher")
        .prefetch_related("volumes")
    )
