from django.conf import settings
from django.db import models
from django.db.models import Q


class FriendshipQuerySet(models.QuerySet):
    def involving(self, user):
        return self.filter(Q(from_user=user) | Q(to_user=user))

    def between(self, a, b):
        return self.filter(Q(from_user=a, to_user=b) | Q(from_user=b, to_user=a))

    def accepted(self):
        return self.filter(status=Friendship.Status.ACCEPTED)

    def pending(self):
        return self.filter(status=Friendship.Status.PENDING)


class Friendship(models.Model):
    """A friend request; once accepted it is a symmetric friendship."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pendiente"
        ACCEPTED = "accepted", "Aceptada"

    from_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_requests")
    to_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="received_requests")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = FriendshipQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["from_user", "to_user"], name="unique_friend_request"),
            models.CheckConstraint(condition=~Q(from_user=models.F("to_user")), name="no_self_friendship"),
        ]

    def other(self, user):
        return self.to_user if self.from_user_id == user.pk else self.from_user


def are_friends(a, b):
    return Friendship.objects.between(a, b).accepted().exists()


def friends_of(user):
    from django.contrib.auth import get_user_model

    links = Friendship.objects.involving(user).accepted()
    ids = {f.to_user_id if f.from_user_id == user.pk else f.from_user_id for f in links}
    return get_user_model().objects.filter(pk__in=ids).order_by("username")


class Block(models.Model):
    """«Bloquear»: the blocked person can't see your profile, find you or send you requests."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocks")
    blocked = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocked_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "blocked"], name="unique_block")]


class Report(models.Model):
    """«Denunciar» a profile or something someone posted. Reviewed by staff in the admin."""

    class Reason(models.TextChoices):
        OFFENSIVE = "offensive", "Ofensivo o inapropiado"
        SPAM = "spam", "Spam o publicidad"
        SPOILER = "spoiler", "Spoilers sin avisar"
        HARASSMENT = "harassment", "Acoso"
        OTHER = "other", "Otro motivo"

    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="reports_sent")
    target = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_received")
    what = models.CharField("qué", max_length=200, blank=True, help_text="Perfil, comentario… con su enlace")
    reason = models.CharField("motivo", max_length=20, choices=Reason.choices, default=Reason.OTHER)
    details = models.TextField("detalles", max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved = models.BooleanField("revisada", default=False)

    class Meta:
        ordering = ["resolved", "-created_at"]

    def __str__(self):
        return f"{self.get_reason_display()} · {self.target}"


def is_blocked(a, b) -> bool:
    """True if either of them blocked the other."""
    if not (getattr(a, "is_authenticated", False) and getattr(b, "pk", None)):
        return False
    return Block.objects.filter(Q(user=a, blocked=b) | Q(user=b, blocked=a)).exists()


def blocked_ids(user) -> set[int]:
    if not user.is_authenticated:
        return set()
    pairs = Block.objects.filter(Q(user=user) | Q(blocked=user)).values_list("user_id", "blocked_id")
    return {b if u == user.pk else u for u, b in pairs}


def can_view_collection(viewer, owner):
    if viewer.is_authenticated and viewer.pk == owner.pk:
        return True
    if is_blocked(viewer, owner):
        return False
    if owner.visibility == owner.Visibility.PUBLIC:
        return True
    if owner.visibility == owner.Visibility.FRIENDS and viewer.is_authenticated:
        return are_friends(viewer, owner)
    return False
