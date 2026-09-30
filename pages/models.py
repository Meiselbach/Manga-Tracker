from django.conf import settings
from django.db import models


class Feedback(models.Model):
    """Suggestions and reports of wrong catalogue data, reviewed in the admin."""

    class Kind(models.TextChoices):
        SUGGESTION = "suggestion", "Sugerencia"
        BUG = "bug", "Algo no funciona"
        WRONG_DATA = "wrong_data", "Dato incorrecto"
        CONTENT = "content", "Contenido inapropiado"

    kind = models.CharField("tipo", max_length=20, choices=Kind.choices, default=Kind.SUGGESTION)
    message = models.TextField("mensaje", max_length=2000)
    page_url = models.CharField("página", max_length=500, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    email = models.EmailField("email de contacto", blank=True)
    resolved = models.BooleanField("resuelto", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["resolved", "-created_at"]
        verbose_name = "comentario"
        verbose_name_plural = "comentarios y reportes"

    def __str__(self):
        return f"{self.get_kind_display()}: {self.message[:60]}"
