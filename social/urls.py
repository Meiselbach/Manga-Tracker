from django.urls import path

from . import club, posts, shelf_contest, views

urlpatterns = [
    path("amigos/", views.friends, name="friends"),
    path("amigos/solicitar/<str:username>/", views.friend_request, name="friend_request"),
    path("amigos/<int:pk>/<str:action>/", views.friend_respond, name="friend_respond"),
    path("amigos/quitar/<str:username>/", views.friend_remove, name="friend_remove"),
    path("fotos/nueva/", posts.post_create, name="post_create"),
    path("fotos/<int:pk>/me-gusta/", posts.post_like, name="post_like"),
    path("fotos/<int:pk>/borrar/", posts.post_delete, name="post_delete"),
    path("estanteria-del-mes/", shelf_contest.contest, name="shelf_contest"),
    path("estanteria-del-mes/<int:pk>/votar/", shelf_contest.vote, name="shelf_vote"),
    path("club/", club.club, name="club"),
    path("club/<int:pk>/", club.club, name="club_pick"),
    path("club/<int:pk>/apuntarme/", club.club_join, name="club_join"),
    path("club/<int:pk>/mensaje/", club.club_post, name="club_post"),
    path("u/<str:username>/", views.profile, name="profile"),
    path("u/<str:username>/bloquear/", views.block_toggle, name="block_toggle"),
    path("u/<str:username>/denunciar/", views.report, name="report"),
    path("u/<str:username>/serie/<int:pk>/", views.profile_series, name="profile_series"),
    path("u/<str:username>/tarjeta.png", views.share_card, name="share_card"),
]
