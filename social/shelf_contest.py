"""Estantería del mes: shelf photos from public profiles, voted by everyone; the winner is featured."""

from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Min
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import PurchasePost, ShelfVote, blocked_ids


def month_start(day: date) -> date:
    return day.replace(day=1)


def previous_month(day: date) -> date:
    first = month_start(day)
    return date(first.year - (first.month == 1), (first.month - 2) % 12 + 1, 1)


def entries(month: date, viewer=None):
    """Shelf photos posted that month by people whose collection is public (the contest is public)."""
    end = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
    qs = (
        PurchasePost.objects.filter(
            kind=PurchasePost.Kind.SHELF,
            hidden=False,
            created_at__date__gte=month,
            created_at__date__lt=end,
            user__visibility="public",
            user__is_active=True,
        )
        .select_related("user")
        .annotate(vote_count=Count("votes"), first_vote=Min("votes__created_at"))
    )
    if viewer is not None and viewer.is_authenticated:
        qs = qs.exclude(user_id__in=blocked_ids(viewer))
    return qs


def winner(month: date):
    """Most votes; on a tie, whoever reached it first. None if nobody voted."""
    best = entries(month).filter(vote_count__gt=0).order_by("-vote_count", "first_vote", "created_at").first()
    return best


def contest(request):
    today = timezone.localdate()
    month = month_start(today)
    shelves = list(entries(month, request.user).order_by("-vote_count", "-created_at"))
    my_vote = None
    if request.user.is_authenticated:
        my_vote = ShelfVote.objects.filter(user=request.user, month=month).values_list("post_id", flat=True).first()
    last = previous_month(today)
    return render(
        request,
        "social/shelf_contest.html",
        {"shelves": shelves, "my_vote": my_vote, "month": month, "last_month": last, "last_winner": winner(last)},
    )


@login_required
@require_POST
def vote(request, pk):
    month = month_start(timezone.localdate())
    post = get_object_or_404(entries(month, request.user), pk=pk)
    if post.user_id == request.user.pk:
        messages.error(request, "No puedes votar tu propia estantería.")
        return redirect("shelf_contest")
    current = ShelfVote.objects.filter(user=request.user, month=month).first()
    if current and current.post_id == post.pk:
        current.delete()
        messages.info(request, "Has quitado tu voto.")
    else:
        ShelfVote.objects.update_or_create(user=request.user, month=month, defaults={"post": post})
        messages.success(request, f"Has votado la estantería de {post.user.name}. Solo cuenta un voto al mes: puedes cambiarlo.")
    return redirect("shelf_contest")
