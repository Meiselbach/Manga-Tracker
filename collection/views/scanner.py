"""Add volumes by scanning or typing an ISBN, including ISBNs not yet in the catalogue."""

import re
from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..catalog.base import get_publisher, isbn13
from ..forms import UnknownIsbnForm
from ..isbn_sources import lookup_isbn
from ..models import CatalogVolume, Publisher, Series, UserSeries, Volume, Wish
from .helpers import best_volume, safe_next_url


@login_required
def scan(request):
    return render(request, "collection/scan.html", {"recent": request.session.get("scanned", [])[-8:][::-1]})


@login_required
def isbn_lookup(request):
    """HTMX: what is this ISBN, and do I have it?"""
    raw = request.GET.get("isbn", "")
    isbn = isbn13(raw) or isbn13(_isbn10_to_13(raw))
    ctx = {"isbn": isbn or raw.strip(), "valid": bool(isbn)}
    if isbn:
        vol = best_volume(CatalogVolume.objects.filter(isbn=isbn).select_related("series", "series__publisher"))
        ctx["vol"] = vol
        if vol:
            entry = UserSeries.objects.filter(user=request.user, series=vol.series).first()
            ctx["entry"] = entry
            ctx["owned"] = bool(entry and entry.volumes.filter(number=vol.number, owned=True).exists())
        else:
            ctx["guess"] = lookup_isbn(isbn)
            ctx["publishers"] = Publisher.objects.order_by("name").values_list("name", flat=True)
    return render(request, "collection/_scan_result.html", ctx)


def _isbn10_to_13(raw):
    digits = re.sub(r"[^0-9Xx]", "", raw or "")
    if len(digits) != 10:
        return ""
    core = "978" + digits[:9]
    check = (10 - sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(core)) % 10) % 10
    return core + str(check)


def _add_owned(request, vol: CatalogVolume, paid_pvp: bool) -> UserSeries:
    """Mark a catalogue volume as owned, creating the series in the user's collection if needed."""
    entry, _ = UserSeries.objects.get_or_create(
        user=request.user,
        series=vol.series,
        defaults={"price_per_volume": vol.price or Decimal("0"), "status": UserSeries.Status.IN_PROGRESS},
    )
    volume = entry.volumes.filter(number=vol.number).first() or Volume(user_series=entry, number=vol.number)
    volume.owned = True
    if vol.price and volume.price_paid is None and paid_pvp:
        volume.price_paid = vol.price
    volume.save()
    entry.save(update_fields=["updated_at"])
    Wish.objects.filter(user=request.user, series=vol.series, number=vol.number).delete()
    scanned = request.session.get("scanned", [])
    scanned.append({"title": vol.title, "series": entry.pk})
    request.session["scanned"] = scanned[-20:]
    return entry


@login_required
@require_POST
def isbn_add(request):
    vol = get_object_or_404(CatalogVolume, pk=request.POST.get("volume"))
    _add_owned(request, vol, bool(request.POST.get("paid_pvp")))
    messages.success(request, f"«{vol.title}» añadido a tu colección.")
    return redirect(safe_next_url(request, "scan"))


@login_required
@require_POST
def isbn_create(request):
    """A scanned ISBN we didn't know: the user confirms the details and it joins the shared catalogue."""
    form = UnknownIsbnForm(request.POST)
    if not form.is_valid():
        first = next(iter(form.errors.values()))[0]
        messages.error(request, f"No he podido añadirlo: {first}")
        return redirect("scan")
    data = form.cleaned_data
    isbn = data["isbn"]
    vol = CatalogVolume.objects.filter(isbn=isbn).first()  # someone else added it meanwhile
    if not vol:
        publisher = get_publisher(data["publisher"]) if data["publisher"] else None
        series = (
            Series.objects.filter(title__iexact=data["series_title"], publisher=publisher).first()
            or Series.objects.create(
                title=data["series_title"], author=data["author"], publisher=publisher, source="user", created_by=request.user
            )
        )
        number = data["number"] or 1
        vol = CatalogVolume.objects.create(
            series=series,
            number=number,
            title=f"{series.title} {number}",
            isbn=isbn,
            price=data["price"],
            cover_url=data["cover_url"],
            release_date=date(data["year"], 1, 1) if data["year"] else None,
            source="user",
            source_id=isbn,
        )
        if not series.cover_url and vol.cover_url:
            series.cover_url = vol.cover_url
            series.save(update_fields=["cover_url"])
    _add_owned(request, vol, bool(request.POST.get("paid_pvp")))
    messages.success(request, f"«{vol.title}» añadido a tu colección y al catálogo. ¡Gracias por completarlo!")
    return redirect("scan")
