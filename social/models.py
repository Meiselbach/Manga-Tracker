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


def can_view_collection(viewer, owner):
    if viewer.is_authenticated and viewer.pk == owner.pk:
        return True
    if owner.visibility == owner.Visibility.PUBLIC:
        return True
    if owner.visibility == owner.Visibility.FRIENDS and viewer.is_authenticated:
        return are_friends(viewer, owner)
    return False
