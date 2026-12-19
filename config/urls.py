from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from collection.views.dashboard import home

urlpatterns = [
    path("", home, name="home"),
    path("admin/", admin.site.urls),
    path("cuenta/", include("accounts.urls")),
    path("cuenta/social/", include("allauth.urls")),
    path("", include("collection.urls")),
    path("", include("social.urls")),
    path("", include("pages.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler404 = "pages.views.error_404"
handler500 = "pages.views.error_500"
