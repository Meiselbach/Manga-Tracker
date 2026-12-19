from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from collection.models import UserSeries
from collection.stats import summarize, user_collection
from collection.views.dashboard import build_dashboard_context, list_context
from collection.views.reviews import review_context
from collection.views.series import series_context
from collection.views.volume_comments import volume_comments_context

from .activity import friends_activity, friends_reading_now
from .affinity import affinity
from .models import Block, Friendship, Report, blocked_ids, can_view_collection, friends_of, is_blocked
from .posts import visible_posts

User = get_user_model()


def relationship(viewer, other):
    """Return (state, friendship) where state is self/friends/sent/received/none."""
    if not viewer.is_authenticated:
        return "none", None
    if viewer.pk == other.pk:
        return "self", None
    link = Friendship.objects.between(viewer, other).first()
    if link is None:
        return "none", None
    if link.status == Friendship.Status.ACCEPTED:
        return "friends", link
    return ("sent" if link.from_user_id == viewer.pk else "received"), link


def _with_volume_counts(users):
    return users.annotate(
        series_total=Count("user_series", distinct=True),
        volumes_total=Count("user_series__volumes", filter=Q(user_series__volumes__owned=True), distinct=True),
    )


@login_required
def friends(request):
    q = request.GET.get("q", "").strip()
    results = []
    if q:
        found = (
            User.objects.filter(Q(username__icontains=q) | Q(display_name__icontains=q))
            .exclude(pk=request.user.pk)
            .exclude(pk__in=blocked_ids(request.user))
            .order_by("username")[:12]
        )
        results = [(u, relationship(request.user, u)[0]) for u in found]
    pending = Friendship.objects.pending()
    return render(
        request,
        "social/friends.html",
        {
            "q": q,
            "results": results,
            "friends": _with_affinity(request.user, _with_volume_counts(friends_of(request.user))),
            "received": pending.filter(to_user=request.user).select_related("from_user"),
            "activity": friends_activity(request.user, limit=20),
            "posts": visible_posts(request.user, [request.user, *friends_of(request.user)])[:24],
            "my_series": UserSeries.objects.filter(user=request.user).select_related("series").order_by("series__title"),
            "reading_now": friends_reading_now(request.user),
            "sent": pending.filter(from_user=request.user).select_related("to_user"),
        },
    )


def _with_affinity(user, friends):
    for f in friends:  # only when they let you see their collection
        f.affinity = affinity(user, f, suggestions=0).percent if can_view_collection(user, f) else None
    return friends


def _back(request, fallback="friends"):
    target = request.POST.get("next", "")
    return redirect(target if target.startswith("/") and not target.startswith("//") else fallback)


@login_required
@require_POST
def friend_request(request, username):
    other = get_object_or_404(User, username=username)
    state, link = relationship(request.user, other)
    if is_blocked(request.user, other):
        messages.error(request, "No puedes enviar una solicitud a esta persona.")
        return _back(request)
    if state == "none":
        Friendship.objects.create(from_user=request.user, to_user=other)
        messages.success(request, f"Solicitud enviada a {other.name}.")
    elif state == "received":
        link.status = Friendship.Status.ACCEPTED
        link.save(update_fields=["status"])
        messages.success(request, f"Ahora eres amigo de {other.name}.")
    return _back(request)


@login_required
@require_POST
def friend_respond(request, pk, action):
    link = get_object_or_404(Friendship, pk=pk, to_user=request.user, status=Friendship.Status.PENDING)
    if action == "accept":
        link.status = Friendship.Status.ACCEPTED
        link.save(update_fields=["status"])
        messages.success(request, f"Ahora eres amigo de {link.from_user.name}.")
    else:
        link.delete()
    return _back(request)


@login_required
@require_POST
def friend_remove(request, username):
    other = get_object_or_404(User, username=username)
    Friendship.objects.between(request.user, other).delete()
    return _back(request)


def profile(request, username):
    owner = get_object_or_404(User, username=username)
    if request.user.is_authenticated and Block.objects.filter(user=owner, blocked=request.user).exists():
        raise Http404  # blocked: as if the profile didn't exist
    state, link = relationship(request.user, owner)
    ctx = {"owner": owner, "state": state, "link": link, "readonly": state != "self"}
    ctx["i_blocked"] = request.user.is_authenticated and Block.objects.filter(user=request.user, blocked=owner).exists()
    ctx["can_view"] = can_view_collection(request.user, owner)
    if ctx["can_view"]:
        summaries = [summarize(e) for e in user_collection(owner)]
        ctx.update(build_dashboard_context(summaries))
        ctx.update(list_context(request, summaries))
        ctx["show_prices"] = state == "self" or owner.show_prices
        ctx["posts"] = visible_posts(request.user, [owner])[:12]
        if request.user.is_authenticated and state != "self":
            ctx["affinity"] = affinity(request.user, owner)
    return render(request, "social/profile.html", ctx)


def profile_series(request, username, pk):
    owner = get_object_or_404(User, username=username)
    if not can_view_collection(request.user, owner):
        return redirect("profile", username=username)
    entry = get_object_or_404(
        UserSeries.objects.select_related("series", "series__publisher").prefetch_related(
            "volumes", "series__catalog_volumes"
        ),
        pk=pk,
        user=owner,
    )
    is_self = request.user.is_authenticated and request.user.pk == owner.pk
    if is_self:
        return redirect("series_detail", pk=pk)
    ctx = series_context(entry, readonly=True, show_prices=owner.show_prices, show_notes=owner.show_notes)
    ctx["owner"] = owner
    if request.user.is_authenticated:
        ctx["mine"] = UserSeries.objects.filter(user=request.user, series=entry.series).first()
        ctx.update(review_context(request.user, entry.series))
        ctx.update(volume_comments_context(request.user, entry.series))
    return render(request, "collection/series_detail.html", ctx)


def share_card(request, username):
    """PNG «mi estantería» card. Cached for an hour; respects the owner's privacy settings."""
    from django.core.cache import cache
    from django.http import Http404, HttpResponse

    from .card import build_card

    owner = get_object_or_404(User, username=username)
    if not can_view_collection(request.user, owner):
        raise Http404
    is_self = request.user.is_authenticated and request.user.pk == owner.pk
    show_prices = owner.show_prices  # the card is meant to be shared, so follow the public setting
    key = f"share-card:{owner.pk}:{int(show_prices)}"
    png = None if request.GET.get("nuevo") and is_self else cache.get(key)
    if png is None:
        png = build_card(owner, show_prices)
        cache.set(key, png, 3600)
    response = HttpResponse(png, content_type="image/png")
    if request.GET.get("descargar"):
        response["Content-Disposition"] = f'attachment; filename="mangashelf-{owner.username}.png"'
    return response


@login_required
@require_POST
def block_toggle(request, username):
    other = get_object_or_404(User, username=username)
    if other == request.user:
        return redirect("profile", username=username)
    block = Block.objects.filter(user=request.user, blocked=other).first()
    if block:
        block.delete()
        messages.info(request, f"Has desbloqueado a {other.name}.")
    else:
        Block.objects.create(user=request.user, blocked=other)
        Friendship.objects.between(request.user, other).delete()
        messages.success(request, f"Has bloqueado a {other.name}. Ya no puede ver tu perfil ni escribirte.")
    return redirect("profile", username=username)


@login_required
def report(request, username):
    target = get_object_or_404(User, username=username)
    if target == request.user:
        return redirect("profile", username=username)
    if request.method == "POST":
        reason = request.POST.get("reason")
        Report.objects.create(
            reporter=request.user,
            target=target,
            what=request.POST.get("what", "")[:200],
            reason=reason if reason in Report.Reason.values else Report.Reason.OTHER,
            details=request.POST.get("details", "")[:1000],
        )
        messages.success(request, "Gracias: revisaremos la denuncia. Si no quieres verle, también puedes bloquearle.")
        return redirect("profile", username=username)
    what = request.GET.get("que", f"Perfil de @{target.username}")[:200]
    return render(request, "social/report.html", {"target": target, "what": what, "reasons": Report.Reason.choices})
