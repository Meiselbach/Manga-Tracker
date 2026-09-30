from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views

urlpatterns = [
    path("entrar/", views.RateLimitedLoginView.as_view(), name="login"),
    path("salir/", auth_views.LogoutView.as_view(), name="logout"),
    path("registro/", views.signup, name="signup"),
    path("bienvenida/", views.welcome, name="welcome"),
    path("ajustes/", views.settings_view, name="settings"),
    path("verificar/<str:token>/", views.verify_email, name="verify_email"),
    path("verificar-reenviar/", views.resend_verification, name="resend_verification"),
    path("exportar/<str:fmt>/", views.export_data, name="export_data"),
    path("borrar/", views.delete_account, name="delete_account"),
    path(
        "contrasena/olvidada/",
        auth_views.PasswordResetView.as_view(
            template_name="accounts/password_reset.html",
            email_template_name="accounts/email_password_reset.txt",
            subject_template_name="accounts/email_password_reset_subject.txt",
            success_url=reverse_lazy("password_reset_done"),
        ),
        name="password_reset",
    ),
    path(
        "contrasena/enviada/",
        auth_views.PasswordResetDoneView.as_view(template_name="accounts/password_reset_done.html"),
        name="password_reset_done",
    ),
    path(
        "contrasena/nueva/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html", success_url=reverse_lazy("password_reset_complete")
        ),
        name="password_reset_confirm",
    ),
    path(
        "contrasena/lista/",
        auth_views.PasswordResetCompleteView.as_view(template_name="accounts/password_reset_complete.html"),
        name="password_reset_complete",
    ),
    path(
        "contrasena/cambiar/",
        auth_views.PasswordChangeView.as_view(
            template_name="accounts/password_change.html", success_url=reverse_lazy("settings")
        ),
        name="password_change",
    ),
]
