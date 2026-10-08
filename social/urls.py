from django.urls import path

from . import views

urlpatterns = [
    path("amigos/", views.friends, name="friends"),
    path("amigos/solicitar/<str:username>/", views.friend_request, name="friend_request"),
    path("amigos/<int:pk>/<str:action>/", views.friend_respond, name="friend_respond"),
    path("amigos/quitar/<str:username>/", views.friend_remove, name="friend_remove"),
    path("u/<str:username>/", views.profile, name="profile"),
    path("u/<str:username>/bloquear/", views.block_toggle, name="block_toggle"),
    path("u/<str:username>/denunciar/", views.report, name="report"),
    path("u/<str:username>/serie/<int:pk>/", views.profile_series, name="profile_series"),
    path("u/<str:username>/tarjeta.png", views.share_card, name="share_card"),
]
