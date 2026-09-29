from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class MangaUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("Perfil", {"fields": ("display_name", "bio", "visibility", "show_prices", "show_notes")}),
    )
    list_display = ("username", "display_name", "email", "visibility", "date_joined")
