"""To-read pile («tsundoku») and marking volumes as read."""

import random

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..models import UserSeries, Volume
from ..stats import user_collection
from .helpers import safe_next_url

MINUTES_PER_VOLUME = 40  # rough reading time of a ~190-page manga volume


@login_required
def to_read(request):
    entries = list(user_collection(request.user).exclude(status=UserSeries.Status.DROPPED).order_by("series__title"))
    dropped_unread = Volume.objects.filter(
        user_series__user=request.user, user_series__status=UserSeries.Status.DROPPED, owned=True, read=False
    ).count()
    groups = []
    for entry in entries:
        vols = sorted(v.number for v in entry.volumes.all() if v.owned and not v.read)
        if vols:
            started = any(v.read for v in entry.volumes.all())
            groups.append({"entry": entry, "numbers": vols, "next": vols[0], "started": started})
    # Series you're already reading first, then the ones with most volumes waiting.
    groups.sort(key=lambda g: (not g["started"], -len(g["numbers"])))
    total = sum(len(g["numbers"]) for g in groups)
    pick = None
    if request.GET.get("sugerir") and groups:
        in_progress = [g for g in groups if g["started"]] or groups
        pick = random.choice(in_progress)
    return render(
        request,
        "collection/to_read.html",
        {
            "groups": groups,
            "total": total,
            "hours": round(total * MINUTES_PER_VOLUME / 60),
            "pick": pick,
            "dropped_unread": dropped_unread,
        },
    )


@login_required
@require_POST
def mark_read(request, pk, number):
    entry = get_object_or_404(UserSeries, pk=pk, user=request.user)
    vol = entry.volumes.filter(number=number).first() or Volume(user_series=entry, number=number, owned=True)
    vol.read = True
    vol.save()
    entry.save(update_fields=["updated_at"])
    messages.success(request, f"¡{entry.series.title} {number} leído!")
    return redirect(safe_next_url(request, "to_read"))
