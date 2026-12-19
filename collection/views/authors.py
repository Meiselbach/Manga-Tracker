"""Author (mangaka) pages and following an author."""

import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from ..models import AuthorFollow, Series, UserSeries
from ..stats import summarize


@login_required
def author(request, name):
    name = name.strip()
    if len(name) < 2:
        raise Http404
    series = list(
        Series.objects.filter(author__icontains=name)
        .select_related("publisher")
        .annotate(volume_count=Count("catalog_volumes__number", distinct=True))
        .order_by("title")
    )
    # «Oku» must not match «Okuda»: keep series where the name is one of the listed authors.
    key = name.lower()
    series = [s for s in series if any(key == a.strip().lower() for a in re.split(r",|&| y ", s.author))] or series
    if not series:
        raise Http404
    mine = {e.series_id: e for e in UserSeries.objects.filter(user=request.user, series__in=series).prefetch_related("volumes")}
    for s in series:
        s.entry = mine.get(s.pk)
        s.summary = summarize(s.entry) if s.entry else None
    return render(
        request,
        "collection/author.html",
        {
            "name": name,
            "series": series,
            "owned_count": len(mine),
            "publishers": sorted({s.publisher.name for s in series if s.publisher}),
            "following": AuthorFollow.objects.filter(user=request.user, key=key).exists(),
        },
    )


@login_required
@require_POST
def author_follow(request, name):
    name = " ".join(name.split())[:120]
    if len(name) < 2:
        raise Http404
    key = name.lower()
    follow = AuthorFollow.objects.filter(user=request.user, key=key).first()
    if follow:
        follow.delete()
        messages.info(request, f"Ya no sigues a {name}.")
    else:
        AuthorFollow.objects.create(user=request.user, name=name, key=key)
        messages.success(request, f"Sigues a {name}: te avisaremos cuando salga algo nuevo suyo en España.")
    return redirect("author", name=name)
