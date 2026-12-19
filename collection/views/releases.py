"""Release calendar for the series you collect."""

from collections import defaultdict
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from ..models import CatalogVolume, UserSeries, Volume


@login_required
def releases(request):
    scope = request.GET.get("ver", "mias")
    today = timezone.localdate()
    start, end = today - timedelta(days=45), today + timedelta(days=120)
    qs = (
        CatalogVolume.objects.filter(release_date__range=(start, end))
        .select_related("series", "series__publisher")
        .order_by("release_date", "series__title", "number")
    )
    mine = dict(UserSeries.objects.filter(user=request.user).values_list("series_id", "pk"))
    owned = set(
        Volume.objects.filter(user_series__user=request.user, owned=True).values_list("user_series__series_id", "number")
    )
    if scope == "mias":
        qs = qs.filter(series_id__in=mine)
    groups = defaultdict(list)
    seen = set()
    for v in qs[:600]:
        key = (v.series_id, v.number)
        if key in seen:  # one entry per volume, regular edition first thanks to ordering + variant check
            continue
        seen.add(key)
        v.is_mine = v.series_id in mine
        v.is_owned = key in owned
        v.entry_pk = mine.get(v.series_id)
        groups[v.release_date.replace(day=1)].append(v)
    return render(
        request,
        "collection/releases.html",
        {"months": sorted(groups.items()), "scope": scope, "today": today, "tracked": len(mine)},
    )
