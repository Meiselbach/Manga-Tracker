from django.contrib import admin

from .models import Block, Friendship, Report


@admin.register(Friendship)
class FriendshipAdmin(admin.ModelAdmin):
    list_display = ("from_user", "to_user", "status", "created_at")
    list_filter = ("status",)


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("created_at", "target", "reason", "what", "reporter", "resolved")
    list_filter = ("resolved", "reason")
    list_editable = ("resolved",)
    search_fields = ("target__username", "what", "details")


@admin.register(Block)
class BlockAdmin(admin.ModelAdmin):
    list_display = ("user", "blocked", "created_at")
