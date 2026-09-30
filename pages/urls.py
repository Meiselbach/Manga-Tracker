from django.urls import path

from . import views

urlpatterns = [
    path("legal/<slug:page>/", views.legal, name="legal"),
    path("sugerencias/", views.feedback, name="feedback"),
]
