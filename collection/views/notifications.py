"""In-app notifications."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from ..models import UserSeries


@login_required
def notifications(request):
    items = list(
        request.user.notifications.select_related("volume", "volume__series", "volume__series__publisher")[:100]
    )
    entries = dict(UserSeries.objects.filter(user=request.user).values_list("series_id", "pk"))
    for n in items:
        n.entry_pk = entries.get(n.volume.series_id) if n.volume else None
    unread = {n.pk for n in items if n.read_at is None}
    response = render(request, "collection/notifications.html", {"items": items, "unread": unread})
    request.user.notifications.filter(pk__in=unread).update(read_at=timezone.now())
    return response
