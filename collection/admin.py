from django.contrib import admin

from .models import Publisher, Series, UserSeries, Volume


@admin.register(Publisher)
class PublisherAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(Series)
class SeriesAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "publisher", "language", "total_volumes")
    list_filter = ("language", "publisher")
    search_fields = ("title", "author")


class VolumeInline(admin.TabularInline):
    model = Volume
    extra = 0


@admin.register(UserSeries)
class UserSeriesAdmin(admin.ModelAdmin):
    list_display = ("series", "user", "status", "price_per_volume")
    list_filter = ("status",)
    search_fields = ("series__title", "user__username")
    inlines = [VolumeInline]
