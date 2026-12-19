"""Comments and ratings per volume, spoiler-free: you only see a volume's comments once you've read it."""

from collections import defaultdict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from ..models import Series, Volume, VolumeComment


def read_numbers(user, series) -> set[int]:
    if not user.is_authenticated:
        return set()
    return set(Volume.objects.filter(user_series__user=user, user_series__series=series, read=True).values_list("number", flat=True))


def volume_comments_context(user, series):
    from social.models import blocked_ids

    read = read_numbers(user, series)
    comments = (
        VolumeComment.objects.filter(series=series, hidden=False)
        .exclude(user_id__in=blocked_ids(user))
        .select_related("user")
    )
    by_number = defaultdict(list)
    for c in comments:
        by_number[c.number].append(c)
    groups = []
    for number in sorted(by_number):
        items = by_number[number]
        rated = [c.rating for c in items if c.rating]
        groups.append({
            "number": number,
            "count": len(items),
            "avg": round(sum(rated) / len(rated), 1) if rated else None,
            "unlocked": number in read,
            "items": items if number in read else [],
        })
    mine = {c.number: c for c in comments if c.user_id == getattr(user, "pk", None)}
    return {"vc_groups": groups, "vc_read": sorted(read), "vc_mine": mine}


@login_required
@require_POST
def volume_comment(request, series_pk):
    series = get_object_or_404(Series, pk=series_pk)
    back = request.POST.get("next", "")
    back = back if back.startswith("/") and not back.startswith("//") else reverse("dashboard")
    try:
        number = int(request.POST.get("number", ""))
    except ValueError:
        return redirect(back)
    if number not in read_numbers(request.user, series):
        messages.error(request, f"Marca el tomo {number} como leído para comentarlo.")
        return redirect(back)
    if request.POST.get("delete"):
        VolumeComment.objects.filter(user=request.user, series=series, number=number).delete()
        return redirect(back)
    rating = request.POST.get("rating")
    rating = int(rating) if rating in {"1", "2", "3", "4", "5"} else None
    text = request.POST.get("text", "").strip()[:1500]
    if not text and not rating:
        messages.error(request, "Escribe algo o pon una nota.")
        return redirect(back)
    VolumeComment.objects.update_or_create(user=request.user, series=series, number=number, defaults={"rating": rating, "text": text})
    messages.success(request, f"Comentario del tomo {number} guardado.")
    return redirect(f"{back}#comentarios")
