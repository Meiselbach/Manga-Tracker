"""Statistics page for your collection."""

from collections import Counter
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from ..models import CatalogVolume
from ..stats import collection_stats, summarize, user_collection


@login_required
def statistics(request):
    entries = list(user_collection(request.user))
    summaries = [summarize(e) for e in entries]
    stats = collection_stats(summaries)
    today = timezone.localdate()

    # Volumes added / read per month over the last 12 months (from the dates the app records).
    months = [(today.replace(day=1) - timedelta(days=31 * i)).replace(day=1) for i in range(11, -1, -1)]
    added, read, spent = Counter(), Counter(), Counter()
    for e in entries:
        for v in e.volumes.all():
            if v.owned:
                when = v.acquired_on or (v.created_at.date() if v.created_at else None)
                if when:
                    added[when.replace(day=1)] += 1
                    spent[when.replace(day=1)] += v.price_paid if v.price_paid is not None else e.price_per_volume
            if v.read_on:
                read[v.read_on.replace(day=1)] += 1
    top_added = max([added[m] for m in months] + [1])
    top_spent = max([spent[m] for m in months] + [Decimal("1")])
    monthly = [
        {
            "month": m,
            "added": added[m],
            "read": read[m],
            "spent": spent[m],
            "added_pct": round(100 * added[m] / top_added),
            "spent_pct": round(100 * float(spent[m]) / float(top_spent)),
        }
        for m in months
    ]

    # Publication year of the volumes you own (from the catalogue).
    owned_keys = {(e.series_id, v.number) for e in entries for v in e.volumes.all() if v.owned}
    years = Counter()
    for v in CatalogVolume.objects.filter(series__in=[e.series_id for e in entries]).exclude(release_date=None):
        if (v.series_id, v.number) in owned_keys and not v.variant:
            years[v.release_date.year] += 1

    def bars(counter, limit=10, money=False):
        items = counter.most_common(limit)
        top = float(items[0][1]) if items and items[0][1] else 1.0
        return [(name, value, round(100 * float(value) / top)) for name, value in items]

    demographics = Counter()
    for s in summaries:
        if s.series.demographic:
            demographics[s.series.demographic] += s.owned_count
    year_items = sorted(years.items())
    top_year = max([n for _, n in year_items] + [1])
    completion = sorted(
        (s for s in summaries if s.total and s.entry.is_wanted), key=lambda s: -(s.progress or 0)
    )
    return render(
        request,
        "collection/statistics.html",
        {
            "stats": stats,
            "monthly": monthly,
            "month_total_added": sum(m["added"] for m in monthly),
            "month_total_spent": sum((m["spent"] for m in monthly), Decimal("0")),
            "publishers": bars(stats.by_publisher),
            "publisher_value": bars(stats.value_by_publisher, money=True),
            "authors": bars(stats.by_author),
            "demographics": bars(demographics),
            "years": [(y, n, round(100 * n / top_year)) for y, n in year_items],
            "completion": completion[:10],
            "biggest": sorted(summaries, key=lambda s: s.owned_count, reverse=True)[:5],
            "status_rows": stats.status_rows(),
        },
    )
