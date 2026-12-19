"""Ratings and reviews per series."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from ..models import Review, Series
from .helpers import safe_next_url


@login_required
@require_POST
def review_save(request, series_pk):
    series = get_object_or_404(Series, pk=series_pk)
    if request.POST.get("delete"):
        Review.objects.filter(user=request.user, series=series).delete()
        messages.success(request, "Opinión borrada.")
    else:
        try:
            rating = int(request.POST.get("rating", 0))
        except ValueError:
            rating = 0
        if not 1 <= rating <= 5:
            messages.error(request, "Elige de 1 a 5 estrellas.")
        else:
            Review.objects.update_or_create(
                user=request.user,
                series=series,
                defaults={
                    "rating": rating,
                    "text": request.POST.get("text", "").strip()[:3000],
                    "spoilers": bool(request.POST.get("spoilers")),
                },
            )
            messages.success(request, "¡Gracias por tu opinión!")
    return redirect(safe_next_url(request, f"/catalogo/{series.pk}/"))


def review_context(user, series):
    from social.models import blocked_ids

    reviews = list(series.reviews.exclude(user_id__in=blocked_ids(user)).select_related("user").order_by("-updated_at")[:30])
    agg = series.reviews.aggregate(avg=Avg("rating"), n=Count("id"))
    return {
        "reviews": reviews,
        "rating_avg": round(agg["avg"], 1) if agg["avg"] else None,
        "rating_count": agg["n"],
        "my_review": next((r for r in reviews if r.user_id == user.pk), None)
        or Review.objects.filter(user=user, series=series).first(),
    }
