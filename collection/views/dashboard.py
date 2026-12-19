"""Landing page, dashboard and the collection list with its filters and sorting."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from social.activity import friends_activity

from ..budget import month_budget
from ..models import Publisher, UserSeries
from ..stats import collection_stats, summarize, user_collection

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
