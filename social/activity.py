"""«Qué leen tus amigos»: a feed built from what friends already record (no extra posting needed)."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from django.utils import timezone

from collection.models import Review, UserSeries, Volume

from .models import can_view_collection, friends_of


@dataclass
class Activity:
    user: object
    kind: str  # added | read | review
    series: object
    entry_pk: int
    when: datetime
    numbers: list = field(default_factory=list)
    review: object = None
    completed: bool = False

    @property
    def numbers_label(self):
        nums = sorted(set(self.numbers))
        if len(nums) > 3:
            return f"{len(nums)} tomos"
        return ("el tomo " if len(nums) == 1 else "los tomos ") + ", ".join(map(str, nums))


def friends_activity(user, days: int = 30, limit: int = 30) -> list[Activity]:
    since = timezone.now() - timedelta(days=days)
    friends = [f for f in friends_of(user) if can_view_collection(user, f)]
    if not friends:
        return []
    groups: dict[tuple, Activity] = {}

    def add(kind, vol, when):
        entry = vol.user_series
        key = (entry.user_id, entry.series_id, kind)
        act = groups.get(key)
        if act is None:
            act = groups[key] = Activity(entry.user, kind, entry.series, entry.pk, when)
        act.numbers.append(vol.number)
        act.when = max(act.when, when)

    vols = Volume.objects.filter(user_series__user__in=friends).select_related(
        "user_series__user", "user_series__series"
    )
    for vol in vols.filter(owned=True, created_at__gte=since):
        add("added", vol, vol.created_at)
    for vol in vols.filter(read=True, read_on__gte=since.date()):
        add("read", vol, timezone.make_aware(datetime.combine(vol.read_on, time(12))))

    # Flag series that the friend now owns completely.
    totals = {}
    for entry in UserSeries.objects.filter(pk__in={a.entry_pk for a in groups.values()}).select_related("series"):
        owned = entry.volumes.filter(owned=True).count()
        totals[entry.pk] = bool(entry.series.total_volumes) and owned >= entry.series.total_volumes
    for act in groups.values():
        act.completed = act.kind == "added" and totals.get(act.entry_pk, False)

    items = list(groups.values())
    for review in Review.objects.filter(user__in=friends, updated_at__gte=since).select_related("user", "series"):
        entry = UserSeries.objects.filter(user=review.user, series=review.series).values_list("pk", flat=True).first()
        items.append(Activity(review.user, "review", review.series, entry or 0, review.updated_at, review=review))
    items.sort(key=lambda a: a.when, reverse=True)
    return items[:limit]


def friends_reading_now(user, limit=8):
    """Series friends read most in the last month — «lo que se lee entre tus amigos»."""
    counts = defaultdict(set)
    series = {}
    for act in friends_activity(user, days=30, limit=200):
        if act.kind == "read":
            counts[act.series.pk].add(act.user.pk)
            series[act.series.pk] = act.series
    ranked = sorted(counts, key=lambda pk: len(counts[pk]), reverse=True)[:limit]
    return [(series[pk], len(counts[pk])) for pk in ranked]
