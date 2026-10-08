import csv
import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.cache import cache
from django.core.mail import send_mail
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from collection.stats import summarize, user_collection
from social.models import friends_of

from .forms import DeleteAccountForm, LoginForm, ProfileForm, SignupForm
from .models import User
from .theme import ACCENT_PRESETS

VERIFY_SALT = "accounts.verify-email"
VERIFY_MAX_AGE = 60 * 60 * 24 * 3  # 3 days


# --- email verification ----------------------------------------------------------------------


def send_verification(request, user):
    token = signing.dumps({"u": user.pk, "e": user.email}, salt=VERIFY_SALT)
    link = request.build_absolute_uri(reverse("verify_email", args=[token]))
    body = render_to_string("accounts/email_verify.txt", {"user": user, "link": link})
    send_mail(f"Confirma tu email en {settings.SITE_NAME}", body, None, [user.email])


def verify_email(request, token):
    try:
        data = signing.loads(token, salt=VERIFY_SALT, max_age=VERIFY_MAX_AGE)
        user = User.objects.get(pk=data["u"], email=data["e"])
    except (signing.BadSignature, User.DoesNotExist):
        messages.error(request, "El enlace no es válido o ha caducado. Pide uno nuevo desde Ajustes.")
        return redirect("home")
    if not user.email_verified:
        user.email_verified = True
        user.save(update_fields=["email_verified"])
    messages.success(request, "¡Email confirmado! Gracias.")
    return redirect("dashboard" if request.user.is_authenticated else "login")


@login_required
@require_POST
def resend_verification(request):
    key = f"verify-resend:{request.user.pk}"
    if cache.get(key):
        messages.info(request, "Acabamos de enviarte uno. Espera un par de minutos.")
    elif request.user.email and not request.user.email_verified:
        send_verification(request, request.user)
        cache.set(key, True, 120)
        messages.success(request, f"Te hemos enviado un enlace a {request.user.email}.")
    return redirect(request.POST.get("next") or "settings")


# --- sign up / log in --------------------------------------------------------------------------


def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="accounts.backends.UsernameOrEmailBackend")
        send_verification(request, user)
        return redirect("welcome")
    return render(request, "accounts/signup.html", {"form": form})


def _client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return forwarded.split(",")[0].strip() or request.META.get("REMOTE_ADDR", "")


class RateLimitedLoginView(auth_views.LoginView):
    """Blocks a username/IP pair for 15 minutes after 5 failed attempts."""

    form_class = LoginForm
    redirect_authenticated_user = True

    def _key(self):
        username = (self.request.POST.get("username") or "").strip().lower()
        return f"login-fail:{_client_ip(self.request)}:{username}"

    def post(self, request, *args, **kwargs):
        if cache.get(self._key(), 0) >= settings.LOGIN_MAX_ATTEMPTS:
            form = self.get_form()
            form.errors.clear()
            form.add_error(None, "Demasiados intentos fallidos. Espera 15 minutos o recupera tu contraseña.")
            return self.render_to_response(self.get_context_data(form=form, locked=True), status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        key = self._key()
        cache.set(key, cache.get(key, 0) + 1, settings.LOGIN_LOCKOUT_SECONDS)
        return super().form_invalid(form)

    def form_valid(self, form):
        cache.delete(self._key())
        return super().form_valid(form)


@login_required
def welcome(request):
    return render(request, "accounts/welcome.html")


# --- settings, export, delete --------------------------------------------------------------------


@login_required
def settings_view(request):
    old_email = request.user.email
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        if user.email != old_email:
            user.email_verified = False
        user.save()
        if user.email and user.email != old_email:
            send_verification(request, user)
            messages.info(request, f"Te hemos enviado un enlace para confirmar {user.email}.")
        messages.success(request, "Ajustes guardados.")
        return redirect("settings")
    return render(request, "accounts/settings.html", {"form": form, "accent_presets": ACCENT_PRESETS})


def collection_rows(user):
    for entry in user_collection(user).order_by("series__title"):
        s = summarize(entry)
        yield entry, s


@login_required
def export_data(request, fmt):
    user = request.user
    stamp = timezone.now().strftime("%Y%m%d")
    if fmt == "xlsx":
        from .excel import build_workbook

        response = HttpResponse(
            build_workbook(user), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response["Content-Disposition"] = f'attachment; filename="mangashelf-{user.username}-{stamp}.xlsx"'
        return response
    if fmt == "csv":
        # Same columns as the original spreadsheet, so it opens straight in Excel.
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="mangashelf-{user.username}-{stamp}.csv"'
        response.write("﻿")  # BOM so Excel detects UTF-8
        writer = csv.writer(response, delimiter=";")
        writer.writerow(["MANGA", "MANGAKA", "EDITORIAL", "ESTADO", "TOMOS", "TOTAL", "FALTAN", "€/V", "€T", "LEIDOS", "TOMOS QUE TENGO", "NOTAS"])
        for entry, s in collection_rows(user):
            writer.writerow(
                [
                    entry.series.title,
                    entry.series.author,
                    entry.series.publisher.name if entry.series.publisher else "",
                    entry.get_status_display(),
                    s.owned_count,
                    s.total or "",
                    s.missing_count,
                    str(entry.price_per_volume).replace(".", ","),
                    str(s.value).replace(".", ","),
                    s.read_count,
                    ", ".join(map(str, s.owned_numbers)),
                    entry.notes,
                ]
            )
        return response

    data = {
        "exported_at": timezone.now().isoformat(),
        "profile": {
            "username": user.username,
            "display_name": user.display_name,
            "email": user.email,
            "bio": user.bio,
            "visibility": user.visibility,
            "date_joined": user.date_joined.isoformat(),
        },
        "friends": [f.username for f in friends_of(user)],
        "collection": [
            {
                "title": entry.series.title,
                "author": entry.series.author,
                "publisher": entry.series.publisher.name if entry.series.publisher else None,
                "language": entry.series.language,
                "status": entry.status,
                "price_per_volume": str(entry.price_per_volume),
                "notes": entry.notes,
                "volumes": [
                    {
                        "number": v.number,
                        "owned": v.owned,
                        "read": v.read,
                        "price_paid": str(v.price_paid) if v.price_paid is not None else None,
                        "acquired_on": v.acquired_on.isoformat() if v.acquired_on else None,
                        "comment": v.comment,
                    }
                    for v in entry.volumes.all()
                ],
            }
            for entry, _ in collection_rows(user)
        ],
    }
    response = HttpResponse(json.dumps(data, ensure_ascii=False, indent=2), content_type="application/json; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="mangashelf-{user.username}-{stamp}.json"'
    return response


@login_required
def delete_account(request):
    form = DeleteAccountForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = request.user
        logout(request)
        user.delete()  # cascades to collection, volumes and friendships
        messages.success(request, "Tu cuenta y todos tus datos se han borrado. ¡Hasta pronto!")
        return redirect("home")
    return render(request, "accounts/delete_account.html", {"form": form})
