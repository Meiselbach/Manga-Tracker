from django.contrib import admin

from .models import Block, ClubMember, ClubMessage, ClubPick, Friendship, PurchasePost, Report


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


@admin.register(ClubPick)
class ClubPickAdmin(admin.ModelAdmin):
    list_display = ("month", "series")
    autocomplete_fields = ("series",)


@admin.register(ClubMessage)
class ClubMessageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "pick", "user", "text", "hidden")
    list_filter = ("hidden", "pick")
    list_editable = ("hidden",)


admin.site.register(ClubMember)


@admin.register(PurchasePost)
class PurchasePostAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "caption", "hidden")
    list_filter = ("hidden",)
    list_editable = ("hidden",)
