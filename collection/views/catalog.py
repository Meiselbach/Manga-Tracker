"""Browse the publisher catalogue and link your series to it."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404, redirect, render

from ..models import Publisher, Series, UserSeries
from .reviews import review_context
from .series import catalog_by_number, get_entry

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
    entry = get_entry(request, pk)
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
