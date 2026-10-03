from django.urls import path

from . import views

urlpatterns = [
    path("legal/<slug:page>/", views.legal, name="legal"),
    path("sugerencias/", views.feedback, name="feedback"),
    path("sw.js", views.service_worker, name="service_worker"),
    path("offline/", views.offline, name="offline"),
    path("offline/urls.json", views.offline_urls, name="offline_urls"),
]
