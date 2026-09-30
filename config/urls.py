from django.contrib import admin
from django.urls import include, path

from collection.views import home

urlpatterns = [
    path("", home, name="home"),
    path("admin/", admin.site.urls),
    path("cuenta/", include("accounts.urls")),
    path("cuenta/social/", include("allauth.urls")),
    path("", include("collection.urls")),
    path("", include("social.urls")),
    path("", include("pages.urls")),
]

handler404 = "pages.views.error_404"
handler500 = "pages.views.error_500"
