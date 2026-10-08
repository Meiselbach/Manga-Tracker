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
    website = models.URLField("web / tienda", blank=True)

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
    cover_url = models.URLField("URL de portada", max_length=500, blank=True)
    shop_url = models.URLField("tienda de la editorial", max_length=500, blank=True)
    original_title = models.CharField("título original", max_length=200, blank=True)
    demographic = models.CharField("demografía", max_length=20, blank=True)
    # Where the catalogue data came from (e.g. "milkyway"); empty for series created by users.
    source = models.CharField(max_length=30, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "series"
        ordering = ["title"]
        indexes = [models.Index(fields=["source"])]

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


def gem_photo_path(instance, filename):
    import uuid

    return f"joyas/{instance.user_series.user_id}/{uuid.uuid4().hex}.jpg"


class Volume(models.Model):
    """State of one numbered volume in a user's series. Rows only exist once something is set."""

    class Gem(models.TextChoices):
        FIRST_EDITION = "first_edition", "Primera edición"
        SPECIAL = "special", "Edición especial o limitada"
        SIGNED = "signed", "Firmado"
        RARE = "rare", "Difícil de encontrar"

    user_series = models.ForeignKey(UserSeries, on_delete=models.CASCADE, related_name="volumes")
    number = models.PositiveSmallIntegerField("tomo")
    owned = models.BooleanField("lo tengo", default=False)
    read = models.BooleanField("leído", default=False)
    price_paid = models.DecimalField("precio pagado (€)", max_digits=7, decimal_places=2, null=True, blank=True)
    acquired_on = models.DateField("fecha de compra", null=True, blank=True)
    comment = models.TextField("comentario", blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    read_on = models.DateField("leído el", null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    # «Joyas de la estantería»: something special about this copy, optionally proven with a photo
    # (e.g. the credits page that says «Primera edición»).
    gem = models.CharField("es una joya", max_length=20, choices=Gem.choices, blank=True)
    gem_photo = models.ImageField("foto que lo demuestra", upload_to=gem_photo_path, blank=True)

    class Meta:
        ordering = ["number"]
        constraints = [models.UniqueConstraint(fields=["user_series", "number"], name="unique_volume_number")]

    def __str__(self):
        return f"{self.user_series} #{self.number}"

    @property
    def is_blank(self):
        return not (self.owned or self.read or self.comment or self.price_paid is not None or self.acquired_on or self.gem)

    def save(self, *args, **kwargs):
        # Remember when a volume was marked as read (for reading stats and friends' activity).
        from django.utils import timezone

        if self.read and not self.read_on:
            self.read_on = timezone.localdate()
        elif not self.read:
            self.read_on = None
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"read_on"}
        super().save(*args, **kwargs)


class CatalogVolume(models.Model):
    """A physical volume as published in Spain, imported from a publisher's catalogue."""

    series = models.ForeignKey(Series, on_delete=models.CASCADE, related_name="catalog_volumes")
    number = models.PositiveSmallIntegerField("tomo")
    variant = models.CharField("variante", max_length=80, blank=True, help_text="Edición especial, limitada…")
    title = models.CharField("título en la tienda", max_length=250)
    isbn = models.CharField("ISBN", max_length=13, blank=True, db_index=True)
    price = models.DecimalField("PVP (€)", max_digits=7, decimal_places=2, null=True, blank=True)
    cover_url = models.URLField("portada", max_length=500, blank=True)
    shop_url = models.URLField("enlace a la tienda", max_length=500, blank=True)
    release_date = models.DateField("fecha de salida", null=True, blank=True)
    # In stock at the publisher's shop: True/False when the source says it, None when it doesn't.
    available = models.BooleanField("disponible en la editorial", null=True, blank=True)
    available_changed_at = models.DateTimeField(null=True, blank=True)
    source = models.CharField(max_length=30)
    source_id = models.CharField(max_length=120)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["series", "number", "variant"]
        constraints = [models.UniqueConstraint(fields=["source", "source_id"], name="unique_catalog_source_item")]

    def __str__(self):
        return self.title


class Wish(models.Model):
    """Something the user wants to buy: a specific volume, or the next volume of a series."""

    class Priority(models.IntegerChoices):
        HIGH = 1, "Lo próximo que compro"
        MEDIUM = 2, "Pronto"
        LOW = 3, "Algún día"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wishes")
    series = models.ForeignKey(Series, on_delete=models.CASCADE, related_name="wishes")
    number = models.PositiveSmallIntegerField("tomo", null=True, blank=True)
    priority = models.PositiveSmallIntegerField("prioridad", choices=Priority.choices, default=Priority.MEDIUM)
    note = models.CharField("nota", max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Gift list: someone with the shared link says they'll buy it. Never shown to the owner, to keep the surprise.
    reserved_by = models.CharField("lo regala", max_length=60, blank=True)
    reserved_key = models.CharField(max_length=32, blank=True)  # lets the same visitor undo it
    reserved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["priority", "created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "series", "number"], name="unique_wish")]

    def __str__(self):
        return f"{self.series.title} #{self.number or '?'}"


class Review(models.Model):
    """A user's rating (1–5) and optional opinion of a series. Visible to every logged-in user."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews")
    series = models.ForeignKey(Series, on_delete=models.CASCADE, related_name="reviews")
    rating = models.PositiveSmallIntegerField("puntuación", choices=[(i, "★" * i) for i in range(1, 6)])
    text = models.TextField("opinión", max_length=3000, blank=True)
    spoilers = models.BooleanField("contiene spoilers", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [models.UniqueConstraint(fields=["user", "series"], name="unique_review")]

    def __str__(self):
        return f"{self.user} · {self.series.title} · {self.rating}★"


class Notification(models.Model):
    """In-app notice, e.g. «sale el tomo 15 de una serie que sigues». Optionally emailed as a digest."""

    class Kind(models.TextChoices):
        NEW_VOLUME = "new_volume", "Nuevo tomo"
        NEW_BY_AUTHOR = "new_by_author", "Novedad de un mangaka que sigues"
        OUT_OF_STOCK = "out_of_stock", "Se ha agotado"
        BACK_IN_STOCK = "back_in_stock", "Vuelve a estar disponible"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.NEW_VOLUME)
    volume = models.ForeignKey(CatalogVolume, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)
    emailed = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "kind", "volume"], name="unique_notification")]

    def __str__(self):
        return f"{self.user} · {self.volume}"


class AuthorFollow(models.Model):
    """«Seguir mangaka»: notify me when something new by this author comes out in Spain."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="followed_authors")
    name = models.CharField("mangaka", max_length=120)
    key = models.CharField(max_length=120)  # lower-case name, for matching
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="unique_author_follow")]

    def __str__(self):
        return f"{self.user} → {self.name}"


class VolumeComment(models.Model):
    """Rating and comment on one volume. Only people who have read that volume can see them (no spoilers)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="volume_comments")
    series = models.ForeignKey(Series, on_delete=models.CASCADE, related_name="volume_comments")
    number = models.PositiveSmallIntegerField("tomo")
    rating = models.PositiveSmallIntegerField("nota", null=True, blank=True, choices=[(i, "★" * i) for i in range(1, 6)])
    text = models.TextField("comentario", max_length=1500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    hidden = models.BooleanField("oculto por moderación", default=False)

    class Meta:
        ordering = ["number", "-updated_at"]
        constraints = [models.UniqueConstraint(fields=["user", "series", "number"], name="one_comment_per_volume")]

    def __str__(self):
        return f"{self.series.title} {self.number} · {self.user}"
