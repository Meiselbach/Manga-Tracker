from django.contrib import admin
from django.urls import include, path

from collection.views import home

urlpatterns = [
    path("", home, name="home"),
    path("admin/", admin.site.urls),
    path("cuenta/", include("accounts.urls")),
    path("", include("collection.urls")),
    path("", include("social.urls")),
]
