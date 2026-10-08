from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import HttpResponse
from django.utils import timezone
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST

from .forms import BulkMarkForm, GemPhotoForm, ImportUploadForm, SeriesEntryForm, VolumeForm
from .catalog.base import variant_rank
from .features import review_context
from social.activity import friends_activity
from .budget import month_budget
from .volume_comments import volume_comments_context
from .importer import WorkbookError, apply_import, find_or_create_series, parse_spec, parse_workbook
from .models import Language, Publisher, Series, UserSeries, Volume, Wish
from .stats import collection_stats, summarize, user_collection

SORTS = {
    "title": ("Título", lambda s: s.series.title.lower(), False),
    "progress": ("Progreso", lambda s: (s.progress or 0, s.owned_count), True),
    "value": ("Valor", lambda s: s.value, True),
    "missing": ("Faltan", lambda s: s.missing_count, True),
    "recent": ("Recientes", lambda s: s.entry.updated_at, True),
}


def home(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "landing.html")


# --- dashboard & list ----------------------------------------------------------------------


def build_dashboard_context(summaries):
    stats = collection_stats(summaries)
    near = sorted(
        (s for s in summaries if s.entry.is_wanted and s.missing_count),
        key=lambda s: (-(s.progress or 0), s.missing_count),
    )[:6]
    publishers = stats.by_publisher.most_common(8)
    top = publishers[0][1] if publishers and publishers[0][1] else 1
    return {
        "stats": stats,
        "near": near,
        "top_value": sorted(summaries, key=lambda s: s.value, reverse=True)[:5],
        "publishers": [(name, count, round(100 * count / top)) for name, count in publishers],
        "authors": stats.by_author.most_common(6),
        "recent": sorted(summaries, key=lambda s: s.entry.updated_at, reverse=True)[:8],
    }


def last_month_shelf():
    from social.shelf_contest import previous_month, winner

    last = previous_month(timezone.localdate())
    found = winner(last)
    return {"post": found, "month": last} if found else None


@login_required
def dashboard(request):
    summaries = [summarize(e) for e in user_collection(request.user)]
    ctx = build_dashboard_context(summaries)
    ctx.update(
        owner=request.user,
        show_prices=True,
        friends_activity=friends_activity(request.user, limit=8),
        budget=month_budget(request.user),
        shelf_winner=last_month_shelf(),
    )
    return render(request, "collection/dashboard.html", ctx)


def filter_summaries(request, summaries):
    status = request.GET.get("status", "")
    publisher = request.GET.get("publisher", "")
    q = request.GET.get("q", "").strip().lower()
    sort = request.GET.get("sort", "title")
    if status:
        summaries = [s for s in summaries if s.entry.status == status]
    if publisher:
        summaries = [s for s in summaries if str(s.series.publisher_id) == publisher]
    if q:
        summaries = [
            s
            for s in summaries
            if q in s.series.title.lower()
            or q in s.series.author.lower()
            or (s.series.publisher and q in s.series.publisher.name.lower())
        ]
    _, key, reverse = SORTS.get(sort, SORTS["title"])
    summaries.sort(key=key, reverse=reverse)
    return summaries, {"status": status, "publisher": publisher, "q": request.GET.get("q", ""), "sort": sort}


def list_context(request, all_summaries):
    summaries, filters = filter_summaries(request, list(all_summaries))
    view = request.GET.get("view") or request.COOKIES.get("collection_view", "grid")
    publisher_ids = {s.series.publisher_id for s in all_summaries}
    return {
        "summaries": summaries,
        "totals": collection_stats(summaries),
        "filters": filters,
        "view": view if view in ("grid", "table") else "grid",
        "sorts": [(k, v[0]) for k, v in SORTS.items()],
        "statuses": UserSeries.Status.choices,
        "status_counts": collection_stats(all_summaries).by_status,
        "publishers": Publisher.objects.filter(pk__in=publisher_ids),
        "total_count": len(all_summaries),
    }


@login_required
def collection_list(request):
    ctx = list_context(request, [summarize(e) for e in user_collection(request.user)])
    ctx.update(owner=request.user, show_prices=True, readonly=False)
    response = render(request, "collection/collection_list.html", ctx)
    response.set_cookie("collection_view", ctx["view"], max_age=60 * 60 * 24 * 365, samesite="Lax")
    return response


# --- add / edit / delete -------------------------------------------------------------------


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
    entry = _get_entry(request, pk)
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


# --- series detail & volumes ----------------------------------------------------------------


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


def _get_entry(request, pk):
    return get_object_or_404(
        UserSeries.objects.select_related("series", "series__publisher").prefetch_related(
            "volumes", "series__catalog_volumes"
        ),
        pk=pk,
        user=request.user,
    )


@login_required
def series_detail(request, pk):
    ctx = series_context(_get_entry(request, pk))
    ctx.update(bulk_form=BulkMarkForm(), owner=request.user, **review_context(request.user, ctx["series"]))
    ctx.update(volume_comments_context(request.user, ctx["series"]))
    ctx["wished"] = set(
        Wish.objects.filter(user=request.user, series=ctx["series"]).values_list("number", flat=True)
    )
    return render(request, "collection/series_detail.html", ctx)


def _tile_response(request, pk, number, *, close_modal=False):
    """Re-render the touched tile and, out-of-band, the series header numbers."""
    ctx = series_context(_get_entry(request, pk))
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
    entry = _get_entry(request, pk)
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
    entry = _get_entry(request, pk)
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
    entry = _get_entry(request, pk)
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


# --- Excel import ---------------------------------------------------------------------------

SESSION_KEY = "import_rows"


@login_required
def import_upload(request):
    form = ImportUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            rows = parse_workbook(form.cleaned_data["file"])
        except WorkbookError as exc:
            form.add_error("file", str(exc))
        else:
            request.session[SESSION_KEY] = [r.to_dict() for r in rows]
            return redirect("import_review")
    return render(request, "collection/import_upload.html", {"form": form})


@login_required
def import_review(request):
    rows = request.session.get(SESSION_KEY)
    if not rows:
        return redirect("import_upload")

    errors = {}
    if request.method == "POST":
        selected = []
        for i, row in enumerate(rows):
            row = dict(row)
            row["include"] = bool(request.POST.get(f"include-{i}"))
            row["owned_spec"] = request.POST.get(f"owned-{i}", row["owned_spec"])
            row["read_spec"] = request.POST.get(f"read-{i}", row["read_spec"])
            if (status := request.POST.get(f"status-{i}")) in UserSeries.Status.values:
                row["status"] = status
            rows[i] = row
            if not row["include"]:
                continue
            try:
                owned = parse_spec(row["owned_spec"])
                parse_spec(row["read_spec"])
            except ValueError as exc:
                errors[i] = str(exc)
                continue
            if row["total"] and owned and max(owned) > row["total"]:
                row["total"] = max(owned)
            selected.append(row)
        request.session[SESSION_KEY] = rows
        if not errors:
            created, updated = apply_import(request.user, selected)
            del request.session[SESSION_KEY]
            messages.success(request, f"Importación hecha: {created} series nuevas, {updated} actualizadas.")
            return redirect("dashboard")

    languages = dict(Language.choices)
    return render(
        request,
        "collection/import_review.html",
        {
            "rows": [
                {**r, "i": i, "error": errors.get(i), "language_label": languages.get(r["language"])}
                for i, r in enumerate(rows)
            ],
            "statuses": UserSeries.Status.choices,
            "warning_count": sum(1 for r in rows if r["warnings"]),
            "has_errors": bool(errors),
        },
    )


@login_required
@require_POST
def import_cancel(request):
    request.session.pop(SESSION_KEY, None)
    return redirect("import_upload")


# --- publisher catalogue ------------------------------------------------------------------------

CATALOG_PAGE = 60


@login_required
def catalog(request):
    q = request.GET.get("q", "").strip()
    publisher = request.GET.get("publisher", "")
    sort = request.GET.get("sort", "recent")
    series = (
        Series.objects.filter(catalog_volumes__isnull=False)
        .select_related("publisher")
        .annotate(volume_count=Count("catalog_volumes__number", distinct=True), latest=Max("catalog_volumes__release_date"))
    )
    if q:
        series = series.filter(Q(title__icontains=q) | Q(author__icontains=q))
    if publisher:
        series = series.filter(publisher_id=publisher)
    series = series.order_by("-latest", "title") if sort == "recent" else series.order_by("title")
    page = Paginator(series, CATALOG_PAGE).get_page(request.GET.get("page"))
    mine = dict(UserSeries.objects.filter(user=request.user).values_list("series_id", "pk"))
    return render(
        request,
        "collection/catalog.html",
        {
            "page": page,
            "mine": mine,
            "filters": {"q": q, "publisher": publisher, "sort": sort},
            "publishers": Publisher.objects.filter(series__catalog_volumes__isnull=False).distinct(),
            "total": Series.objects.filter(catalog_volumes__isnull=False).distinct().count(),
        },
    )


@login_required
def catalog_series(request, pk):
    series = get_object_or_404(Series.objects.select_related("publisher"), pk=pk)
    mine = UserSeries.objects.filter(user=request.user, series=series).first()
    volumes = sorted(catalog_by_number(series).values(), key=lambda v: v.number)
    variants = series.catalog_volumes.exclude(variant="")
    prices = [v.price for v in volumes if v.price]
    return render(
        request,
        "collection/catalog_series.html",
        {
            "series": series,
            "mine": mine,
            "volumes": volumes,
            "variants": variants,
            "price_from": min(prices) if prices else None,
            "shop_url": series.shop_url or (series.publisher.website if series.publisher else ""),
            **review_context(request.user, series),
        },
    )


@login_required
def series_link(request, pk):
    """Point one of the user's series at the matching catalogue series (when auto-matching failed)."""
    entry = _get_entry(request, pk)
    if request.method == "POST":
        target = get_object_or_404(Series, pk=request.POST.get("target"), catalog_volumes__isnull=False)
        if UserSeries.objects.filter(user=request.user, series=target).exclude(pk=entry.pk).exists():
            messages.error(request, "Ya tienes esa serie del catálogo en tu colección.")
            return redirect("series_link", pk=pk)
        old = entry.series
        entry.series = target
        entry.save(update_fields=["series", "updated_at"])
        if target.total_volumes and old.total_volumes and old.total_volumes > target.total_volumes:
            target.total_volumes = old.total_volumes
            target.save(update_fields=["total_volumes"])
        # Drop the old series if it was a private leftover nobody else uses.
        if not old.user_entries.exists() and not old.catalog_volumes.exists():
            old.delete()
        messages.success(request, f"«{entry.series.title}» vinculada con el catálogo.")
        return redirect("series_detail", pk=pk)

    q = request.GET.get("q", entry.series.title).strip()
    results = Series.objects.none()
    if len(q) >= 2:
        results = (
            Series.objects.filter(catalog_volumes__isnull=False)
            .filter(Q(title__icontains=q) | Q(original_title__icontains=q) | Q(author__icontains=q))
            .exclude(pk=entry.series_id)
            .select_related("publisher")
            .distinct()[:24]
        )
    return render(request, "collection/series_link.html", {"entry": entry, "q": q, "results": results})
