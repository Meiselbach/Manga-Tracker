"""Tell collectors when a new volume of a series they follow appears in the catalogue."""

from collections import defaultdict

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string

from .models import CatalogVolume, Notification, UserSeries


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
