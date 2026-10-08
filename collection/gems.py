"""Joyas de la estantería: the special copies in a collection, plus the volumes you got before they sold out."""

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from .models import CatalogVolume, Volume


def collection_gems(owner):
    marked = list(
        Volume.objects.filter(user_series__user=owner, owned=True)
        .exclude(gem="")
        .select_related("user_series__series", "user_series__series__publisher")
        .order_by("user_series__series__title", "number")
    )
    # Owned volumes the publisher has since sold out, bought before it ran out.
    sold_out = {
        (cv.series_id, cv.number): cv
        for cv in CatalogVolume.objects.filter(
            available=False,
            series__in=Volume.objects.filter(user_series__user=owner, owned=True).values("user_series__series"),
        )
    }
    in_time = []
    if sold_out:
        for v in Volume.objects.filter(user_series__user=owner, owned=True).select_related("user_series__series"):
            cv = sold_out.get((v.user_series.series_id, v.number))
            if not cv:
                continue
            got = v.acquired_on or (v.created_at.date() if v.created_at else None)
            if got and (cv.available_changed_at is None or got <= cv.available_changed_at.date()):
                in_time.append((v, cv))
    return {"marked": marked, "in_time": in_time}


def gems(request, username):
    from social.models import can_view_collection

    owner = get_object_or_404(get_user_model(), username=username)
    if not can_view_collection(request.user, owner):
        raise Http404
    return render(request, "collection/gems.html", {"owner": owner, **collection_gems(owner)})
