from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class Language(models.TextChoices):
    ES = "es", "Castellano"
    CA = "ca", "Català"
    EN = "en", "English"
    FR = "fr", "Français"
    DE = "de", "Deutsch"
    IT = "it", "Italiano"
    JA = "ja", "日本語"
    OTHER = "other", "Otro"


class Publisher(models.Model):
    name = models.CharField("editorial", max_length=80)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(Lower("name"), name="unique_publisher_name_ci")]

    def __str__(self):
        return self.name


class Series(models.Model):
    """A specific edition of a work (e.g. Berserk – Panini – castellano). Shared by all users."""

    title = models.CharField("título", max_length=200)
    author = models.CharField("mangaka", max_length=200, blank=True)
    publisher = models.ForeignKey(Publisher, on_delete=models.PROTECT, null=True, blank=True, related_name="series")
    language = models.CharField("idioma", max_length=8, choices=Language.choices, default=Language.ES)
    total_volumes = models.PositiveSmallIntegerField(
        "tomos totales", null=True, blank=True, help_text="Déjalo vacío si no lo sabes."
    )
    cover_url = models.URLField("URL de portada", blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "series"
        ordering = ["title"]

    def __str__(self):
        return f"{self.title} ({self.publisher or 'sin editorial'})"

    @property
    def hue(self):
        """Stable hue used to paint the generated cover when there is no image."""
        return sum(ord(c) * (i + 3) for i, c in enumerate(self.title.lower())) % 360


class UserSeries(models.Model):
    """A series inside one user's collection."""

    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "En proceso"
        ONGOING = "ongoing", "Emisión"
        COMPLETED = "completed", "Completado"
        DROPPED = "dropped", "Dropeado"

    # Series whose missing volumes the user actually wants to buy (Excel: "FALTAN QUIERO").
    WANTED_STATUSES = (Status.IN_PROGRESS, Status.ONGOING)

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="user_series")
    series = models.ForeignKey(Series, on_delete=models.CASCADE, related_name="user_entries")
    status = models.CharField("estado", max_length=12, choices=Status.choices, default=Status.IN_PROGRESS)
    price_per_volume = models.DecimalField(
        "precio por tomo (€)", max_digits=7, decimal_places=2, default=Decimal("0.00")
    )
    notes = models.TextField("notas", blank=True)
    added_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "user series"
        constraints = [models.UniqueConstraint(fields=["user", "series"], name="unique_user_series")]

    def __str__(self):
        return f"{self.user} · {self.series.title}"

    @property
    def is_wanted(self):
        return self.status in self.WANTED_STATUSES


class Volume(models.Model):
    """State of one numbered volume in a user's series. Rows only exist once something is set."""

    user_series = models.ForeignKey(UserSeries, on_delete=models.CASCADE, related_name="volumes")
    number = models.PositiveSmallIntegerField("tomo")
    owned = models.BooleanField("lo tengo", default=False)
    read = models.BooleanField("leído", default=False)
    price_paid = models.DecimalField("precio pagado (€)", max_digits=7, decimal_places=2, null=True, blank=True)
    acquired_on = models.DateField("fecha de compra", null=True, blank=True)
    comment = models.TextField("comentario", blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["number"]
        constraints = [models.UniqueConstraint(fields=["user_series", "number"], name="unique_volume_number")]

    def __str__(self):
        return f"{self.user_series} #{self.number}"

    @property
    def is_blank(self):
        return not (self.owned or self.read or self.comment or self.price_paid is not None or self.acquired_on)
