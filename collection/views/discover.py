"""Recommendations based on the authors, genres and publishers you collect."""

import random
import re
from collections import Counter

from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count
from django.shortcuts import render

from ..models import CatalogVolume, Review, Series, UserSeries
from ..stats import summarize, user_collection


def taste_profile(user):
    """Weights per author, publisher and demographic from what the user owns and how they rated it."""
    weights = {"author": Counter(), "publisher": Counter(), "demographic": Counter()}
    ratings = dict(Review.objects.filter(user=user).values_list("series_id", "rating"))
    for entry in user_collection(user):
        s = summarize(entry)
        if not s.owned_count:
            continue
        w = min(s.owned_count, 10) * (1 + (ratings.get(entry.series_id, 3) - 3) * 0.5)
        if entry.status == UserSeries.Status.DROPPED:
            w *= 0.3
        for a in re.split(r",|&| y ", entry.series.author):
            if a.strip():
                weights["author"][a.strip().lower()] += w
        if entry.series.publisher_id:
            weights["publisher"][entry.series.publisher_id] += w * 0.3
        if entry.series.demographic:
            weights["demographic"][entry.series.demographic] += w * 0.5
    return weights


@login_required
def discover(request):
    mode = request.GET.get("modo", "gustos")
    mine = set(UserSeries.objects.filter(user=request.user).values_list("series_id", flat=True))
    candidates = list(
        Series.objects.filter(catalog_volumes__number=1)
        .exclude(pk__in=mine)
        .select_related("publisher")
        .annotate(avg=Avg("reviews__rating"), volume_count=Count("catalog_volumes__number", distinct=True))
        .distinct()
    )
    picks = []
    if mode == "azar" or not mine:
        picks = [(s, "Al azar") for s in random.sample(candidates, min(12, len(candidates)))]
    else:
        profile = taste_profile(request.user)
        scored = []
        for s in candidates:
            authors = [a.strip() for a in re.split(r",|&| y ", s.author) if a.strip()]
            a_score = max((profile["author"].get(a.lower(), 0) for a in authors), default=0)
            score = a_score * 3 + profile["publisher"].get(s.publisher_id, 0) + profile["demographic"].get(s.demographic, 0)
            score += (s.avg or 0) * 2 + random.random()  # a bit of variety between visits
            if a_score:
                reason = f"Porque tienes obras de {next(a for a in authors if profile['author'].get(a.lower()))}"
            elif s.demographic and profile["demographic"].get(s.demographic):
                reason = f"Te gusta el {s.demographic.lower()}"
            elif s.avg:
                reason = f"Valorada con {s.avg:.1f}★ por la comunidad"
            else:
                reason = f"De {s.publisher.name}" if s.publisher else "Para probar algo nuevo"
            scored.append((score, s, reason))
        scored.sort(key=lambda t: t[0], reverse=True)
        picks = [(s, reason) for _, s, reason in scored[:12]]
    first_volumes = {
        v.series_id: v
        for v in CatalogVolume.objects.filter(series__in=[s for s, _ in picks], number=1).order_by("variant")
    }
    items = [(s, reason, first_volumes.get(s.pk)) for s, reason in picks]
    return render(request, "collection/discover.html", {"items": items, "mode": mode, "has_collection": bool(mine)})
