from django.contrib import messages
from django.core.cache import cache
from django.http import Http404
from django.shortcuts import redirect, render

from .forms import FeedbackForm
from .models import Feedback

LEGAL_PAGES = {
    "aviso-legal": ("Aviso legal", "pages/legal_aviso.html"),
    "privacidad": ("Política de privacidad", "pages/legal_privacidad.html"),
    "cookies": ("Política de cookies", "pages/legal_cookies.html"),
}


def legal(request, page):
    if page not in LEGAL_PAGES:
        raise Http404
    title, template = LEGAL_PAGES[page]
    return render(request, template, {"title": title, "pages": LEGAL_PAGES})


def feedback(request):
    initial = {
        "kind": request.GET.get("tipo") if request.GET.get("tipo") in Feedback.Kind.values else Feedback.Kind.SUGGESTION,
        "page_url": request.GET.get("url", "")[:500],
        "email": request.user.email if request.user.is_authenticated else "",
    }
    if request.GET.get("sobre"):
        initial["message"] = f"Sobre «{request.GET['sobre'][:150]}»: "
    form = FeedbackForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        ip = request.META.get("REMOTE_ADDR", "")
        key = f"feedback:{ip}"
        if form.cleaned_data.get("website") or cache.get(key, 0) >= 10:  # bot or flooding
            return redirect("home")
        cache.set(key, cache.get(key, 0) + 1, 3600)
        item = form.save(commit=False)
        item.user = request.user if request.user.is_authenticated else None
        item.save()
        messages.success(request, "¡Gracias! Lo revisaremos pronto.")
        return redirect(item.page_url if item.page_url.startswith("/") and not item.page_url.startswith("//") else "home")
    return render(request, "pages/feedback.html", {"form": form})


def error_404(request, exception):
    return render(request, "404.html", status=404)


def error_500(request):
    return render(request, "500.html", status=500)
