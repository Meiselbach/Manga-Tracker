from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models


class User(AbstractUser):
    class Visibility(models.TextChoices):
        PUBLIC = "public", "Pública"
        FRIENDS = "friends", "Solo amigos"
        PRIVATE = "private", "Privada"

    display_name = models.CharField("nombre visible", max_length=60, blank=True)
    bio = models.CharField("bio", max_length=200, blank=True)
    visibility = models.CharField(
        "quién puede ver tu colección",
        max_length=10,
        choices=Visibility.choices,
        default=Visibility.FRIENDS,
    )
    show_prices = models.BooleanField("mostrar precios a otros", default=False)
    show_notes = models.BooleanField("mostrar comentarios de tomos a otros", default=False)
    email_verified = models.BooleanField("email verificado", default=False)
    email_notifications = models.BooleanField("avisarme por email de tomos nuevos de mis series", default=True)
    accent_color = models.CharField(
        "color de acento",
        max_length=7,
        blank=True,
        validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "Usa un color en formato #RRGGBB.")],
        help_text="Vacío = el azul de MangaShelf.",
    )
    # Secret part of the public gift-list link (/regalos/<token>/); empty = the wishlist isn't shared.
    wishlist_token = models.CharField(max_length=32, blank=True, db_index=True)
    monthly_budget = models.DecimalField(
        "presupuesto mensual (€)", max_digits=7, decimal_places=2, null=True, blank=True,
        help_text="Cuánto quieres gastar en manga al mes. Vacío = sin presupuesto.",
    )

    @property
    def name(self):
        return self.display_name or self.username

    @property
    def initials(self):
        parts = self.name.split()
        return "".join(p[0] for p in parts[:2]).upper() or "?"

    @property
    def hue(self):
        """Stable hue for the avatar, derived from the username."""
        return sum(ord(c) * (i + 7) for i, c in enumerate(self.username)) % 360
