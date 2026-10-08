"""«Presupuesto»: what you spent on manga this month and what's still coming out from your series."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from .models import CatalogVolume, UserSeries, Volume

ZERO = Decimal("0")
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


@dataclass
class MonthBudget:
    month_name: str
    budget: Decimal | None
    spent: Decimal = ZERO
    bought: int = 0
    upcoming: list = field(default_factory=list)  # (catalog volume, price) still to come this month
    upcoming_cost: Decimal = ZERO

    @property
    def projected(self) -> Decimal:
        return self.spent + self.upcoming_cost

    @property
    def left(self) -> Decimal | None:
        return None if self.budget is None else self.budget - self.spent

    @property
    def spent_pct(self) -> int:
        return min(100, round(100 * self.spent / self.budget)) if self.budget else 0

    @property
    def projected_pct(self) -> int:
        return min(100, round(100 * self.projected / self.budget)) if self.budget else 0

    @property
    def over(self) -> bool:
        return self.budget is not None and self.projected > self.budget


def month_budget(user, today: date | None = None) -> MonthBudget:
    today = today or timezone.localdate()
    start = today.replace(day=1)
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    result = MonthBudget(month_name=MONTHS[start.month - 1], budget=user.monthly_budget)

    # Bought this month: the purchase date, or when it was added if there's no date.
    bought = Volume.objects.filter(user_series__user=user, owned=True).filter(
        Q(acquired_on__gte=start, acquired_on__lt=end) | Q(acquired_on__isnull=True, created_at__date__gte=start, created_at__date__lt=end)
    ).select_related("user_series")
    for v in bought:
        result.spent += v.price_paid if v.price_paid is not None else v.user_series.price_per_volume
        result.bought += 1

    # Still to come this month from series you're collecting and don't own yet.
    entries = {e.series_id: e for e in UserSeries.objects.filter(user=user, status__in=UserSeries.WANTED_STATUSES)}
    owned = set(Volume.objects.filter(user_series__user=user, owned=True).values_list("user_series__series_id", "number"))
    seen = set()
    for cv in (
        CatalogVolume.objects.filter(series_id__in=entries, variant="", release_date__gte=today, release_date__lt=end)
        .select_related("series")
        .order_by("release_date")
    ):
        if (cv.series_id, cv.number) in owned or (cv.series_id, cv.number) in seen:
            continue
        seen.add((cv.series_id, cv.number))
        price = cv.price if cv.price is not None else entries[cv.series_id].price_per_volume
        result.upcoming.append((cv, price))
        result.upcoming_cost += price
    return result
