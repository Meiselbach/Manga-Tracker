"""Wishlist and the shareable gift list where others reserve what they will buy."""

import re
import secrets
from collections import Counter, defaultdict
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..models import CatalogVolume, Series, Wish
from .helpers import best_volume, safe_next_url


@login_required
def wishlist(request):
    wishes = _with_catalog(list(Wish.objects.filter(user=request.user).select_related("series", "series__publisher")))
    totals = Counter()
    for w in wishes:
        if w.cat and w.cat.price:
            totals[w.priority] += w.cat.price
    groups = [(value, label, [w for w in wishes if w.priority == value], totals[value]) for value, label in Wish.Priority.choices]
    return render(
        request,
        "collection/wishlist.html",
        {
            "groups": groups,
            "total": sum(totals.values(), Decimal("0")),
            "count": len(wishes),
            "share_url": request.build_absolute_uri(reverse("gift_list", args=[request.user.wishlist_token]))
            if request.user.wishlist_token
            else "",
        },
    )


def _with_catalog(wishes):
    catalog = defaultdict(list)
    for v in CatalogVolume.objects.filter(series__in={w.series_id for w in wishes}):
        catalog[(v.series_id, v.number)].append(v)
    for w in wishes:
        w.cat = best_volume(catalog.get((w.series_id, w.number or 1), []))
    return wishes


@login_required
@require_POST
def wishlist_share(request):
    """Turn the public gift-list link on (new secret link) or off."""
    user = request.user
    if request.POST.get("off"):
        user.wishlist_token = ""
        Wish.objects.filter(user=user).update(reserved_by="", reserved_key="", reserved_at=None)
        messages.success(request, "Tu lista de regalos ya no se puede ver con el enlace.")
    else:
        user.wishlist_token = secrets.token_urlsafe(16)
        messages.success(request, "Listo: copia el enlace y compártelo con quien quieras.")
    user.save(update_fields=["wishlist_token"])
    return redirect("wishlist")


def gift_list(request, token):
    """Public, no login: someone's wishlist, so family and friends can buy a present without repeating."""
    owner = get_object_or_404(get_user_model(), wishlist_token=token, is_active=True) if token else None
    if owner is None:
        raise Http404
    if request.user == owner:
        return redirect("wishlist")  # the owner never sees what is reserved
    key = request.session.setdefault("gift_key", secrets.token_hex(8))
    wishes = _with_catalog(list(Wish.objects.filter(user=owner).select_related("series", "series__publisher")))
    for w in wishes:
        w.mine = bool(w.reserved_key) and w.reserved_key == key
    free = [w for w in wishes if not w.reserved_key]
    taken = [w for w in wishes if w.reserved_key]
    return render(request, "collection/gift_list.html", {"owner": owner, "free": free, "taken": taken, "token": token})


@require_POST
def gift_reserve(request, token, pk):
    wish = get_object_or_404(Wish, pk=pk, user__wishlist_token=token, user__is_active=True)
    if not token or request.user == wish.user:
        raise Http404
    key = request.session.setdefault("gift_key", secrets.token_hex(8))
    if request.POST.get("undo"):
        if wish.reserved_key == key:
            Wish.objects.filter(pk=wish.pk).update(reserved_by="", reserved_key="", reserved_at=None)
    elif not wish.reserved_key:
        name = " ".join(request.POST.get("name", "").split())[:60]
        Wish.objects.filter(pk=wish.pk, reserved_key="").update(reserved_by=name, reserved_key=key, reserved_at=timezone.now())
        messages.success(request, f"Apuntado: tú regalas {wish}. {wish.user.name} no lo verá.")
    return redirect("gift_list", token=token)


@login_required
@require_POST
def wish_add(request):
    series = get_object_or_404(Series, pk=request.POST.get("series"))
    numbers = [int(n) for n in re.findall(r"\d+", request.POST.get("number", ""))][:100] or [None]
    priority = int(request.POST.get("priority") or Wish.Priority.MEDIUM)
    for number in numbers:
        Wish.objects.update_or_create(user=request.user, series=series, number=number, defaults={"priority": priority})
    label = ", ".join(str(n) for n in numbers if n)
    messages.success(request, f"Añadido a tu lista de deseos: {series.title}{f' ({label})' if label else ''}.")
    return redirect(safe_next_url(request, "wishlist"))


@login_required
@require_POST
def wish_update(request, pk):
    wish = get_object_or_404(Wish, pk=pk, user=request.user)
    if request.POST.get("delete"):
        wish.delete()
    elif (priority := request.POST.get("priority")) and priority.isdigit():
        wish.priority = int(priority)
        wish.save(update_fields=["priority"])
    return redirect(safe_next_url(request, "wishlist"))
