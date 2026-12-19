"""A series in your collection: add, edit, delete, detail page and per-volume actions."""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST

from ..catalog.base import variant_rank
from ..forms import BulkMarkForm, GemPhotoForm, SeriesEntryForm, VolumeForm
from ..importer import find_or_create_series
from ..models import Publisher, Series, UserSeries, Volume, Wish
from ..stats import summarize
from .reviews import review_context
from .volume_comments import volume_comments_context


def _save_volume(vol):
    """Persist a volume, or drop its row once nothing is recorded on it."""
    if vol.is_blank:
        if vol.pk:
            vol.delete()
    else:
        vol.save()
        if vol.owned:  # bought it: it no longer belongs on the wishlist
            Wish.objects.filter(
                user_id=vol.user_series.user_id, series_id=vol.user_series.series_id, number=vol.number
            ).delete()


def _save_volumes(entry, owned, read):
    """Sync owned/read flags with the given number lists, keeping per-volume comments and prices."""
    owned, read = set(owned), set(read)
    existing = {v.number: v for v in entry.volumes.all()}
    for number in owned | read | existing.keys():
        vol = existing.get(number) or Volume(user_series=entry, number=number)
        vol.owned, vol.read = number in owned, number in read
        _save_volume(vol)


def _series_initial(series):
    return {
        "series_id": series.pk,
        "title": series.title,
        "author": series.author,
        "publisher": series.publisher.name if series.publisher else "",
        "language": series.language,
        "total_volumes": series.total_volumes,
        "cover_url": series.cover_url,
    }


def _update_series_meta(series, d):
    """Total and cover are shared catalogue data any collector can improve."""
    changed = []
    if d.get("total_volumes") and d["total_volumes"] != series.total_volumes:
        series.total_volumes = d["total_volumes"]
        changed.append("total_volumes")
    if d.get("cover_url") and d["cover_url"] != series.cover_url:
        series.cover_url = d["cover_url"]
        changed.append("cover_url")
    if changed:
        series.save(update_fields=changed)


def _lock_identity(form):
    for name in SeriesEntryForm.IDENTITY_FIELDS:
        form.fields[name].disabled = True


@login_required
def series_add(request):
    prefill = None
    if series_id := request.GET.get("series") or request.POST.get("series_id"):
        prefill = Series.objects.filter(pk=series_id).select_related("publisher").first()
        if prefill and (existing := UserSeries.objects.filter(user=request.user, series=prefill).first()):
            messages.info(request, "Esa serie ya está en tu colección.")
            return redirect("series_detail", pk=existing.pk)

    if request.method == "POST":
        form = SeriesEntryForm(request.POST, initial=_series_initial(prefill) if prefill else None)
        if prefill:
            _lock_identity(form)
        if form.is_valid():
            d = form.cleaned_data
            with transaction.atomic():
                series = prefill or find_or_create_series(
                    request.user,
                    title=d["title"].strip(),
                    author=d["author"].strip(),
                    publisher_name=d["publisher"].strip(),
                    language=d["language"],
                    total=d["total_volumes"],
                )
                if existing := UserSeries.objects.filter(user=request.user, series=series).first():
                    messages.info(request, "Esa serie ya estaba en tu colección.")
                    return redirect("series_detail", pk=existing.pk)
                _update_series_meta(series, d)
                entry = UserSeries.objects.create(
                    user=request.user,
                    series=series,
                    status=d["status"],
                    price_per_volume=d["price_per_volume"],
                    notes=d["notes"],
                )
                _save_volumes(entry, d["owned"], d["read"])
            messages.success(request, f"«{series.title}» añadida a tu colección.")
            return redirect("series_detail", pk=entry.pk)
    else:
        initial = {"price_per_volume": Decimal("8.50"), "status": UserSeries.Status.IN_PROGRESS}
        if prefill:
            initial.update(_series_initial(prefill))
            prices = sorted(v.price for v in prefill.catalog_volumes.all() if v.price)
            if prices:
                initial["price_per_volume"] = prices[len(prices) // 2]
            if prefill.total_volumes:
                initial["owned"] = "1" if prefill.total_volumes == 1 else f"1-{prefill.total_volumes}"
        form = SeriesEntryForm(initial=initial)
        if prefill:
            _lock_identity(form)

    return render(
        request,
        "collection/series_form.html",
        {"form": form, "prefill": prefill, "publisher_names": Publisher.objects.values_list("name", flat=True)},
    )


@login_required
def series_edit(request, pk):
    entry = get_entry(request, pk)
    if request.method == "POST":
        form = SeriesEntryForm(request.POST, entry=entry)
        if form.is_valid():
            d = form.cleaned_data
            series = entry.series
            with transaction.atomic():
                if not form.fields["title"].disabled:
                    publisher = None
                    if name := d["publisher"].strip():
                        publisher = Publisher.objects.filter(name__iexact=name).first()
                        publisher = publisher or Publisher.objects.create(name=name)
                    series.title, series.author = d["title"].strip(), d["author"].strip()
                    series.publisher, series.language = publisher, d["language"]
                series.total_volumes, series.cover_url = d["total_volumes"], d["cover_url"]
                series.save()
                entry.status, entry.price_per_volume, entry.notes = d["status"], d["price_per_volume"], d["notes"]
                entry.save()
                _save_volumes(entry, d["owned"], d["read"])
            messages.success(request, "Cambios guardados.")
            return redirect("series_detail", pk=entry.pk)
    else:
        form = SeriesEntryForm(entry=entry)
    return render(
        request,
        "collection/series_form.html",
        {"form": form, "entry": entry, "publisher_names": Publisher.objects.values_list("name", flat=True)},
    )


@login_required
@require_POST
def series_delete(request, pk):
    entry = get_object_or_404(UserSeries, pk=pk, user=request.user)
    title = entry.series.title
    entry.delete()
    messages.success(request, f"«{title}» eliminada de tu colección.")
    return redirect("collection")


def catalog_by_number(series):
    """Publisher catalogue volumes of a series, one per number (regular edition preferred)."""
    result = {}
    for cv in series.catalog_volumes.all():
        if cv.number not in result or variant_rank(cv.variant) < variant_rank(result[cv.number].variant):
            result[cv.number] = cv
    return result


def volume_tiles(entry, volumes, catalog):
    by_number = {v.number: v for v in volumes}
    total = entry.series.total_volumes or 0
    highest = max(by_number, default=0)
    # Unknown totals get one extra empty tile so the next volume can be marked.
    upto = max(total, highest + (0 if total else 1), 1)
    return [(n, by_number.get(n), catalog.get(n)) for n in range(1, upto + 1)]


def series_context(entry, *, readonly=False, show_prices=True, show_notes=True):
    catalog = catalog_by_number(entry.series)
    summary = summarize(entry)
    return {
        "entry": entry,
        "series": entry.series,
        "summary": summary,
        "tiles": volume_tiles(entry, list(entry.volumes.all()), catalog),
        "missing_to_buy": [(n, catalog.get(n)) for n in summary.missing_numbers] if entry.is_wanted else [],
        "shop_url": entry.series.shop_url or (entry.series.publisher.website if entry.series.publisher else ""),
        "readonly": readonly,
        "show_prices": show_prices,
        "show_notes": show_notes,
    }


def get_entry(request, pk):
    return get_object_or_404(
        UserSeries.objects.select_related("series", "series__publisher").prefetch_related(
            "volumes", "series__catalog_volumes"
        ),
        pk=pk,
        user=request.user,
    )


@login_required
def series_detail(request, pk):
    ctx = series_context(get_entry(request, pk))
    ctx.update(bulk_form=BulkMarkForm(), owner=request.user, **review_context(request.user, ctx["series"]))
    ctx.update(volume_comments_context(request.user, ctx["series"]))
    ctx["wished"] = set(
        Wish.objects.filter(user=request.user, series=ctx["series"]).values_list("number", flat=True)
    )
    return render(request, "collection/series_detail.html", ctx)


def _tile_response(request, pk, number, *, close_modal=False):
    """Re-render the touched tile and, out-of-band, the series header numbers."""
    ctx = series_context(get_entry(request, pk))
    _, vol, cat = next((t for t in ctx["tiles"] if t[0] == number), (number, None, None))
    html = render_to_string(
        "collection/series_detail.html#tile", {**ctx, "n": number, "vol": vol, "cat": cat}, request=request
    )
    html += render_to_string("collection/series_detail.html#series_numbers", {**ctx, "oob": True}, request=request)
    html += render_to_string("collection/series_detail.html#volume_notes", {**ctx, "oob": True}, request=request)
    response = HttpResponse(html)
    if close_modal:
        response["HX-Trigger"] = "closeModal"
    return response


@login_required
@require_POST
def volume_cycle(request, pk, number):
    """One tap cycles a volume: nothing → owned → owned & read → nothing."""
    entry = get_entry(request, pk)
    vol = entry.volumes.filter(number=number).first() or Volume(user_series=entry, number=number)
    if not vol.owned:
        vol.owned, vol.read = True, False
    elif not vol.read:
        vol.read = True
    else:
        vol.owned = vol.read = False
    _save_volume(vol)
    entry.save(update_fields=["updated_at"])
    return _tile_response(request, pk, number)


@login_required
def volume_edit(request, pk, number):
    entry = get_entry(request, pk)
    vol = entry.volumes.filter(number=number).first() or Volume(user_series=entry, number=number)
    if request.method == "POST":
        form = VolumeForm(request.POST, instance=vol)
        photo = GemPhotoForm(request.POST, request.FILES)
        if form.is_valid() and photo.is_valid():
            vol = form.save(commit=False)
            if photo.cleaned_data["gem_photo"] and vol.gem:
                from social.posts import clean_photo

                if vol.gem_photo:
                    vol.gem_photo.delete(save=False)
                vol.gem_photo.save("joya.jpg", clean_photo(photo.cleaned_data["gem_photo"]), save=False)
            elif not vol.gem and vol.gem_photo:
                vol.gem_photo.delete(save=False)
            _save_volume(vol)
            entry.save(update_fields=["updated_at"])
            return _tile_response(request, pk, number, close_modal=True)
    else:
        form = VolumeForm(instance=vol)
    return render(
        request,
        "collection/volume_form.html",
        {"form": form, "entry": entry, "number": number, "cat": catalog_by_number(entry.series).get(number)},
    )


@login_required
@require_POST
def series_bulk(request, pk):
    entry = get_entry(request, pk)
    form = BulkMarkForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Revisa los tomos: " + "; ".join(e for errs in form.errors.values() for e in errs))
        return redirect("series_detail", pk=pk)
    numbers, action = form.cleaned_data["volumes"], form.cleaned_data["action"]
    existing = {v.number: v for v in entry.volumes.all()}
    with transaction.atomic():
        for n in numbers:
            vol = existing.get(n) or Volume(user_series=entry, number=n)
            if action in ("own", "unown"):
                vol.owned = action == "own"
            else:
                vol.read = action == "read"
            _save_volume(vol)
        total = entry.series.total_volumes
        if action == "own" and total and max(numbers) > total:
            entry.series.total_volumes = max(numbers)
            entry.series.save(update_fields=["total_volumes"])
        entry.save(update_fields=["updated_at"])
    messages.success(request, f"{len(numbers)} tomos actualizados.")
    return redirect("series_detail", pk=pk)


@login_required
def catalog_search(request):
    q = request.GET.get("title", "").strip()
    results = []
    if len(q) >= 2:
        mine = UserSeries.objects.filter(user=request.user).values_list("series_id", flat=True)
        results = (
            Series.objects.filter(title__icontains=q).exclude(pk__in=mine).select_related("publisher")[:6]
        )
    return render(request, "collection/_catalog_results.html", {"results": results})
