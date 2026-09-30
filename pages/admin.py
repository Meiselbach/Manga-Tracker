from django.contrib import admin

from .models import Feedback


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ("created_at", "kind", "short", "user", "page_url", "resolved")
    list_filter = ("resolved", "kind")
    list_editable = ("resolved",)
    search_fields = ("message", "page_url", "email")

    @admin.display(description="mensaje")
    def short(self, obj):
        return obj.message[:80]
