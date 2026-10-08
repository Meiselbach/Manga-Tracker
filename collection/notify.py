"""Tell collectors when a new volume of a series they follow appears in the catalogue."""

import re
from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils import timezone

from .models import AuthorFollow, CatalogVolume, Notification, UserSeries, Wish


def notify_new_volumes(volume_ids, *, previously_known_series: set[int]) -> int:
    """Create notifications for newly imported volumes.

    Only series that already had catalogue volumes before this import count (the first import of a
    publisher must not flood everyone), special editions are skipped, and users who dropped the
    series or already own that number are not notified.
    """
    volumes = [
        v
        for v in CatalogVolume.objects.filter(pk__in=volume_ids, variant="").select_related("series")
        if v.series_id in previously_known_series
    ]
    if not volumes:
        return 0
    followers = defaultdict(list)
    for entry in (
        UserSeries.objects.filter(series__in={v.series_id for v in volumes})
        .exclude(status=UserSeries.Status.DROPPED)
        .prefetch_related("volumes")
    ):
        followers[entry.series_id].append(entry)
    created = 0
    for v in volumes:
        for entry in followers.get(v.series_id, []):
            if any(vol.number == v.number and vol.owned for vol in entry.volumes.all()):
                continue
            _, made = Notification.objects.get_or_create(user_id=entry.user_id, kind=Notification.Kind.NEW_VOLUME, volume=v)
            created += made
    return created


def notify_stock_changes(sold_out_ids, restocked_ids) -> int:
    """«Se ha agotado» / «Vuelve a estar disponible» for people who still want that volume.

    Wanting it = it's on their wishlist, or the series is in their collection (not dropped, not
    completed) and they don't own that number.
    """
    created = 0
    for ids, kind in ((sold_out_ids, Notification.Kind.OUT_OF_STOCK), (restocked_ids, Notification.Kind.BACK_IN_STOCK)):
        volumes = list(CatalogVolume.objects.filter(pk__in=ids, variant="").select_related("series"))
        if not volumes:
            continue
        series_ids = {v.series_id for v in volumes}
        collectors = defaultdict(list)
        for entry in UserSeries.objects.filter(series__in=series_ids, status__in=UserSeries.WANTED_STATUSES).prefetch_related("volumes"):
            collectors[entry.series_id].append(entry)
        wishes = defaultdict(set)
        for user_id, series_id, number in Wish.objects.filter(series__in=series_ids).values_list("user_id", "series_id", "number"):
            wishes[(series_id, number)].add(user_id)
        for v in volumes:
            users = set(wishes[(v.series_id, v.number)])
            for entry in collectors[v.series_id]:
                if not any(vol.number == v.number and vol.owned for vol in entry.volumes.all()):
                    users.add(entry.user_id)
            for user_id in users:
                _, made = Notification.objects.get_or_create(user_id=user_id, kind=kind, volume=v)
                created += made
    return created


def author_keys(author: str) -> set[str]:
    return {a.strip().lower() for a in re.split(r",|&|/| y ", author or "") if a.strip()}


def notify_followed_authors(volume_ids) -> int:
    """New releases by mangakas you follow, in series you don't have yet (those get the normal notice).

    Only recent or upcoming releases count, so importing a publisher's whole backlist doesn't flood anyone.
    """
    since = timezone.localdate() - timedelta(days=60)
    volumes = list(
        CatalogVolume.objects.filter(pk__in=volume_ids, variant="", release_date__gte=since).select_related("series")
    )
    if not volumes:
        return 0
    follows = defaultdict(set)
    for user_id, key in AuthorFollow.objects.values_list("user_id", "key"):
        follows[key].add(user_id)
    if not follows:
        return 0
    has_series = defaultdict(set)
    for user_id, series_id in UserSeries.objects.filter(series__in={v.series_id for v in volumes}).values_list("user_id", "series_id"):
        has_series[series_id].add(user_id)
    created = 0
    for v in volumes:
        users = set().union(*(follows.get(k, set()) for k in author_keys(v.series.author))) - has_series[v.series_id]
        for user_id in users:
            _, made = Notification.objects.get_or_create(user_id=user_id, kind=Notification.Kind.NEW_BY_AUTHOR, volume=v)
            created += made
    return created


def send_email_digests() -> int:
    """One email per user with the notifications not emailed yet (respects the user's preference)."""
    pending = (
        Notification.objects.filter(emailed=False, read_at__isnull=True, user__email_notifications=True)
        .exclude(user__email="")
        .select_related("user", "volume", "volume__series")
    )
    by_user = defaultdict(list)
    for n in pending:
        by_user[n.user].append(n)
    for user, items in by_user.items():
        body = render_to_string("collection/email_new_volumes.txt", {"user": user, "items": items, "SITE_URL": settings.SITE_URL})
        subject = (
            f"Nuevo tomo: {items[0].volume.title}" if len(items) == 1 else f"{len(items)} tomos nuevos de tus series"
        )
        send_mail(subject, body, None, [user.email])
        Notification.objects.filter(pk__in=[n.pk for n in items]).update(emailed=True)
    return len(by_user)
