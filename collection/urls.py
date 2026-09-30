from django.urls import path

from . import features, views

urlpatterns = [
    path("panel/", views.dashboard, name="dashboard"),
    path("coleccion/", views.collection_list, name="collection"),
    path("coleccion/nueva/", views.series_add, name="series_add"),
    path("coleccion/buscar/", views.catalog_search, name="catalog_search"),
    path("serie/<int:pk>/", views.series_detail, name="series_detail"),
    path("serie/<int:pk>/editar/", views.series_edit, name="series_edit"),
    path("serie/<int:pk>/borrar/", views.series_delete, name="series_delete"),
    path("serie/<int:pk>/marcar/", views.series_bulk, name="series_bulk"),
    path("serie/<int:pk>/vincular/", views.series_link, name="series_link"),
    path("serie/<int:pk>/tomo/<int:number>/ciclo/", views.volume_cycle, name="volume_cycle"),
    path("serie/<int:pk>/tomo/<int:number>/", views.volume_edit, name="volume_edit"),
    path("catalogo/", views.catalog, name="catalog"),
    path("catalogo/<int:pk>/", views.catalog_series, name="catalog_series"),
    path("escanear/", features.scan, name="scan"),
    path("escanear/buscar/", features.isbn_lookup, name="isbn_lookup"),
    path("escanear/anadir/", features.isbn_add, name="isbn_add"),
    path("novedades/", features.releases, name="releases"),
    path("deseos/", features.wishlist, name="wishlist"),
    path("deseos/anadir/", features.wish_add, name="wish_add"),
    path("deseos/<int:pk>/", features.wish_update, name="wish_update"),
    path("opinion/<int:series_pk>/", features.review_save, name="review_save"),
    path("autor/<path:name>/", features.author, name="author"),
    path("descubre/", features.discover, name="discover"),
    path("estadisticas/", features.statistics, name="statistics"),
    path("importar/", views.import_upload, name="import_upload"),
    path("importar/revisar/", views.import_review, name="import_review"),
    path("importar/cancelar/", views.import_cancel, name="import_cancel"),
]
