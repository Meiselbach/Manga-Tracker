"""Scanner, release calendar, wishlist, reviews, author pages, Discover and statistics."""

import random
import re
import secrets
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .catalog.base import get_publisher, isbn13, variant_rank
from .forms import UnknownIsbnForm
from .isbn_sources import lookup_isbn
from .models import AuthorFollow, CatalogVolume, Notification, Publisher, Review, Series, UserSeries, Volume, Wish
from .stats import collection_stats, summarize, user_collection


def _safe_next(request, fallback):
    target = request.POST.get("next") or request.GET.get("next") or ""
    return target if target.startswith("/") and not target.startswith("//") else fallback


def best_volume(qs):
    """Among catalogue volumes for the same number, prefer the regular edition."""
    return min(qs, key=lambda v: variant_rank(v.variant), default=None)


# --- Scanner / add by ISBN ----------------------------------------------------------------------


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
    return redirect(_safe_next(request, "scan"))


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


# --- Release calendar ----------------------------------------------------------------------------


@login_required
def releases(request):
    scope = request.GET.get("ver", "mias")
    today = timezone.localdate()
    start, end = today - timedelta(days=45), today + timedelta(days=120)
    qs = (
        CatalogVolume.objects.filter(release_date__range=(start, end))
        .select_related("series", "series__publisher")
        .order_by("release_date", "series__title", "number")
    )
    mine = dict(UserSeries.objects.filter(user=request.user).values_list("series_id", "pk"))
    owned = set(
        Volume.objects.filter(user_series__user=request.user, owned=True).values_list("user_series__series_id", "number")
    )
    if scope == "mias":
        qs = qs.filter(series_id__in=mine)
    groups = defaultdict(list)
    seen = set()
    for v in qs[:600]:
        key = (v.series_id, v.number)
        if key in seen:  # one entry per volume, regular edition first thanks to ordering + variant check
            continue
        seen.add(key)
        v.is_mine = v.series_id in mine
        v.is_owned = key in owned
        v.entry_pk = mine.get(v.series_id)
        groups[v.release_date.replace(day=1)].append(v)
    return render(
        request,
        "collection/releases.html",
        {"months": sorted(groups.items()), "scope": scope, "today": today, "tracked": len(mine)},
    )


# --- Wishlist ------------------------------------------------------------------------------------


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
    return redirect(_safe_next(request, "wishlist"))


@login_required
@require_POST
def wish_update(request, pk):
    wish = get_object_or_404(Wish, pk=pk, user=request.user)
    if request.POST.get("delete"):
        wish.delete()
    elif (priority := request.POST.get("priority")) and priority.isdigit():
        wish.priority = int(priority)
        wish.save(update_fields=["priority"])
    return redirect(_safe_next(request, "wishlist"))


# --- Reviews ------------------------------------------------------------------------------------------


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
    return redirect(_safe_next(request, f"/catalogo/{series.pk}/"))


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


# --- Author page --------------------------------------------------------------------------------------


@login_required
def author(request, name):
    name = name.strip()
    if len(name) < 2:
        raise Http404
    series = list(
        Series.objects.filter(author__icontains=name)
        .select_related("publisher")
        .annotate(volume_count=Count("catalog_volumes__number", distinct=True))
        .order_by("title")
    )
    # «Oku» must not match «Okuda»: keep series where the name is one of the listed authors.
    key = name.lower()
    series = [s for s in series if any(key == a.strip().lower() for a in re.split(r",|&| y ", s.author))] or series
    if not series:
        raise Http404
    mine = {e.series_id: e for e in UserSeries.objects.filter(user=request.user, series__in=series).prefetch_related("volumes")}
    for s in series:
        s.entry = mine.get(s.pk)
        s.summary = summarize(s.entry) if s.entry else None
    return render(
        request,
        "collection/author.html",
        {
            "name": name,
            "series": series,
            "owned_count": len(mine),
            "publishers": sorted({s.publisher.name for s in series if s.publisher}),
            "following": AuthorFollow.objects.filter(user=request.user, key=key).exists(),
        },
    )


@login_required
@require_POST
def author_follow(request, name):
    name = " ".join(name.split())[:120]
    if len(name) < 2:
        raise Http404
    key = name.lower()
    follow = AuthorFollow.objects.filter(user=request.user, key=key).first()
    if follow:
        follow.delete()
        messages.info(request, f"Ya no sigues a {name}.")
    else:
        AuthorFollow.objects.create(user=request.user, name=name, key=key)
        messages.success(request, f"Sigues a {name}: te avisaremos cuando salga algo nuevo suyo en España.")
    return redirect("author", name=name)


# --- Discover -----------------------------------------------------------------------------------------


def taste_profile(user):
    """Weights per author, publisher and demographic from what the user owns and how they rated it."""
    weights = {"author": Counter(), "publisher": Counter(), "demographic": Counter()}
    ratings = dict(Review.objects.filter(user=user).values_list("series_id", "rating"))
    for entry in user_collection(user):
        s = summarize(entry)
        if not s.owned_count:
            continue
        w = min(s.owned_count, 10) * (1 + (ratings.get(entry.series_id, 3) - 3) * 0.5)
        if entry.status == UserSeries.Status.DROPPED:
            w *= 0.3
        for a in re.split(r",|&| y ", entry.series.author):
            if a.strip():
                weights["author"][a.strip().lower()] += w
        if entry.series.publisher_id:
            weights["publisher"][entry.series.publisher_id] += w * 0.3
        if entry.series.demographic:
            weights["demographic"][entry.series.demographic] += w * 0.5
    return weights


@login_required
def discover(request):
    mode = request.GET.get("modo", "gustos")
    mine = set(UserSeries.objects.filter(user=request.user).values_list("series_id", flat=True))
    candidates = list(
        Series.objects.filter(catalog_volumes__number=1)
        .exclude(pk__in=mine)
        .select_related("publisher")
        .annotate(avg=Avg("reviews__rating"), volume_count=Count("catalog_volumes__number", distinct=True))
        .distinct()
    )
    picks = []
    if mode == "azar" or not mine:
        picks = [(s, "Al azar") for s in random.sample(candidates, min(12, len(candidates)))]
    else:
        profile = taste_profile(request.user)
        scored = []
        for s in candidates:
            authors = [a.strip() for a in re.split(r",|&| y ", s.author) if a.strip()]
            a_score = max((profile["author"].get(a.lower(), 0) for a in authors), default=0)
            score = a_score * 3 + profile["publisher"].get(s.publisher_id, 0) + profile["demographic"].get(s.demographic, 0)
            score += (s.avg or 0) * 2 + random.random()  # a bit of variety between visits
            if a_score:
                reason = f"Porque tienes obras de {next(a for a in authors if profile['author'].get(a.lower()))}"
            elif s.demographic and profile["demographic"].get(s.demographic):
                reason = f"Te gusta el {s.demographic.lower()}"
            elif s.avg:
                reason = f"Valorada con {s.avg:.1f}★ por la comunidad"
            else:
                reason = f"De {s.publisher.name}" if s.publisher else "Para probar algo nuevo"
            scored.append((score, s, reason))
        scored.sort(key=lambda t: t[0], reverse=True)
        picks = [(s, reason) for _, s, reason in scored[:12]]
    first_volumes = {
        v.series_id: v
        for v in CatalogVolume.objects.filter(series__in=[s for s, _ in picks], number=1).order_by("variant")
    }
    items = [(s, reason, first_volumes.get(s.pk)) for s, reason in picks]
    return render(request, "collection/discover.html", {"items": items, "mode": mode, "has_collection": bool(mine)})


# --- Statistics -----------------------------------------------------------------------------------


@login_required
def statistics(request):
    entries = list(user_collection(request.user))
    summaries = [summarize(e) for e in entries]
    stats = collection_stats(summaries)
    today = timezone.localdate()

    # Volumes added / read per month over the last 12 months (from the dates the app records).
    months = [(today.replace(day=1) - timedelta(days=31 * i)).replace(day=1) for i in range(11, -1, -1)]
    added, read, spent = Counter(), Counter(), Counter()
    for e in entries:
        for v in e.volumes.all():
            if v.owned:
                when = v.acquired_on or (v.created_at.date() if v.created_at else None)
                if when:
                    added[when.replace(day=1)] += 1
                    spent[when.replace(day=1)] += v.price_paid if v.price_paid is not None else e.price_per_volume
            if v.read_on:
                read[v.read_on.replace(day=1)] += 1
    top_added = max([added[m] for m in months] + [1])
    top_spent = max([spent[m] for m in months] + [Decimal("1")])
    monthly = [
        {
            "month": m,
            "added": added[m],
            "read": read[m],
            "spent": spent[m],
            "added_pct": round(100 * added[m] / top_added),
            "spent_pct": round(100 * float(spent[m]) / float(top_spent)),
        }
        for m in months
    ]

    # Publication year of the volumes you own (from the catalogue).
    owned_keys = {(e.series_id, v.number) for e in entries for v in e.volumes.all() if v.owned}
    years = Counter()
    for v in CatalogVolume.objects.filter(series__in=[e.series_id for e in entries]).exclude(release_date=None):
        if (v.series_id, v.number) in owned_keys and not v.variant:
            years[v.release_date.year] += 1

    def bars(counter, limit=10, money=False):
        items = counter.most_common(limit)
        top = float(items[0][1]) if items and items[0][1] else 1.0
        return [(name, value, round(100 * float(value) / top)) for name, value in items]

    demographics = Counter()
    for s in summaries:
        if s.series.demographic:
            demographics[s.series.demographic] += s.owned_count
    year_items = sorted(years.items())
    top_year = max([n for _, n in year_items] + [1])
    completion = sorted(
        (s for s in summaries if s.total and s.entry.is_wanted), key=lambda s: -(s.progress or 0)
    )
    return render(
        request,
        "collection/statistics.html",
        {
            "stats": stats,
            "monthly": monthly,
            "month_total_added": sum(m["added"] for m in monthly),
            "month_total_spent": sum((m["spent"] for m in monthly), Decimal("0")),
            "publishers": bars(stats.by_publisher),
            "publisher_value": bars(stats.value_by_publisher, money=True),
            "authors": bars(stats.by_author),
            "demographics": bars(demographics),
            "years": [(y, n, round(100 * n / top_year)) for y, n in year_items],
            "completion": completion[:10],
            "biggest": sorted(summaries, key=lambda s: s.owned_count, reverse=True)[:5],
            "status_rows": stats.status_rows(),
        },
    )


# --- To-read pile («tsundoku») ---------------------------------------------------------------------

MINUTES_PER_VOLUME = 40  # rough reading time of a ~190-page manga volume


@login_required
def to_read(request):
    entries = list(user_collection(request.user).exclude(status=UserSeries.Status.DROPPED).order_by("series__title"))
    dropped_unread = Volume.objects.filter(
        user_series__user=request.user, user_series__status=UserSeries.Status.DROPPED, owned=True, read=False
    ).count()
    groups = []
    for entry in entries:
        vols = sorted(v.number for v in entry.volumes.all() if v.owned and not v.read)
        if vols:
            started = any(v.read for v in entry.volumes.all())
            groups.append({"entry": entry, "numbers": vols, "next": vols[0], "started": started})
    # Series you're already reading first, then the ones with most volumes waiting.
    groups.sort(key=lambda g: (not g["started"], -len(g["numbers"])))
    total = sum(len(g["numbers"]) for g in groups)
    pick = None
    if request.GET.get("sugerir") and groups:
        in_progress = [g for g in groups if g["started"]] or groups
        pick = random.choice(in_progress)
    return render(
        request,
        "collection/to_read.html",
        {
            "groups": groups,
            "total": total,
            "hours": round(total * MINUTES_PER_VOLUME / 60),
            "pick": pick,
            "dropped_unread": dropped_unread,
        },
    )


@login_required
@require_POST
def mark_read(request, pk, number):
    entry = get_object_or_404(UserSeries, pk=pk, user=request.user)
    vol = entry.volumes.filter(number=number).first() or Volume(user_series=entry, number=number, owned=True)
    vol.read = True
    vol.save()
    entry.save(update_fields=["updated_at"])
    messages.success(request, f"¡{entry.series.title} {number} leído!")
    return redirect(_safe_next(request, "to_read"))


# --- Notifications ------------------------------------------------------------------------------------


@login_required
def notifications(request):
    items = list(
        request.user.notifications.select_related("volume", "volume__series", "volume__series__publisher")[:100]
    )
    entries = dict(UserSeries.objects.filter(user=request.user).values_list("series_id", "pk"))
    for n in items:
        n.entry_pk = entries.get(n.volume.series_id) if n.volume else None
    unread = {n.pk for n in items if n.read_at is None}
    response = render(request, "collection/notifications.html", {"items": items, "unread": unread})
    request.user.notifications.filter(pk__in=unread).update(read_at=timezone.now())
    return response


# --- Year in review («Tu año en manga») --------------------------------------------------------------

MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def year_summary(user, year: int) -> dict:
    entries = list(user_collection(user))
    added, read, spent = [], [], Decimal("0")
    by_month, series_added, series_read = Counter(), Counter(), Counter()
    for e in entries:
        for v in e.volumes.all():
            when = v.acquired_on or (v.created_at.date() if v.created_at else None)
            if v.owned and when and when.year == year:
                added.append((when, e, v))
                spent += v.price_paid if v.price_paid is not None else e.price_per_volume
                by_month[when.month] += 1
                series_added[e.pk] += 1
            if v.read_on and v.read_on.year == year:
                read.append((v.read_on, e, v))
                series_read[e.pk] += 1
    by_entry = {e.pk: e for e in entries}
    authors, publishers = Counter(), Counter()
    for _, e, _ in read or added:
        for a in re.split(r",|&| y ", e.series.author):
            if a.strip():
                authors[a.strip()] += 1
        if e.series.publisher:
            publishers[e.series.publisher.name] += 1

    def first_year(entry):
        dates = [
            (v.acquired_on or (v.created_at.date() if v.created_at else None)) for v in entry.volumes.all() if v.owned
        ]
        dates = [d for d in dates if d]
        return min(dates).year if dates else None

    started = [by_entry[pk] for pk in series_added if first_year(by_entry[pk]) == year]
    completed = [s.entry for s in (summarize(by_entry[pk]) for pk in series_added) if s.is_complete]
    reviews = list(
        Review.objects.filter(user=user, updated_at__year=year).select_related("series").order_by("-rating", "-updated_at")
    )
    top_month = by_month.most_common(1)[0] if by_month else None
    top_read = series_read.most_common(1)[0] if series_read else None
    return {
        "year": year,
        "added": len(added),
        "read": len(read),
        "spent": spent,
        "hours": round(len(read) * MINUTES_PER_VOLUME / 60),
        "series_started": started,
        "series_completed": completed,
        "top_author": authors.most_common(1)[0] if authors else None,
        "top_publisher": publishers.most_common(1)[0] if publishers else None,
        "top_month": (MONTHS[top_month[0] - 1], top_month[1]) if top_month else None,
        "top_read": (by_entry[top_read[0]], top_read[1]) if top_read else None,
        "first": min(added, key=lambda t: t[0]) if added else None,
        "last": max(added, key=lambda t: t[0]) if added else None,
        "favorite": reviews[0] if reviews else None,
        "monthly": [(MONTHS[m - 1][:3], by_month[m], round(100 * by_month[m] / max(by_month.values(), default=1))) for m in range(1, 13)],
    }


@login_required
def year_review(request, year=None):
    today = timezone.localdate()
    # In January the default is the year that just ended.
    year = year or (today.year - 1 if today.month == 1 else today.year)
    if year > today.year or year < 2000:
        raise Http404
    summary = year_summary(request.user, year)
    years = sorted(
        {d.year for d in Volume.objects.filter(user_series__user=request.user).values_list("created_at", flat=True) if d}
        | {today.year},
        reverse=True,
    )
    return render(request, "collection/year_review.html", {"s": summary, "years": years})


@login_required
def year_review_image(request, year):
    from django.http import HttpResponse

    from .year_card import build_year_card

    response = HttpResponse(build_year_card(request.user, year_summary(request.user, year)), content_type="image/png")
    if request.GET.get("descargar"):
        response["Content-Disposition"] = f'attachment; filename="mi-{year}-en-manga.png"'
    return response


# --- Mi mes en manga (monthly wrap-up) -----------------------------------------------------------------


def month_summary(user, year: int, month: int) -> dict:
    """Like the yearly wrap-up, for one month: what you bought, read and spent, and how it compares."""
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    prev_start = date(year - (month == 1), (month - 2) % 12 + 1, 1)
    entries = list(user_collection(user))
    added, read, spent, prev_spent = [], [], Decimal("0"), Decimal("0")
    series_read, authors = Counter(), Counter()
    for e in entries:
        for v in e.volumes.all():
            when = v.acquired_on or (v.created_at.date() if v.created_at else None)
            price = v.price_paid if v.price_paid is not None else e.price_per_volume
            if v.owned and when and start <= when < end:
                added.append((when, e, v))
                spent += price
            elif v.owned and when and prev_start <= when < start:
                prev_spent += price
            if v.read_on and start <= v.read_on < end:
                read.append((v.read_on, e, v))
                series_read[e.pk] += 1
    by_entry = {e.pk: e for e in entries}
    for _, e, _ in read or added:
        for a in re.split(r",|&| y ", e.series.author):
            if a.strip():
                authors[a.strip()] += 1
    touched = {e.pk for _, e, _ in added}
    completed = [s.entry for s in (summarize(by_entry[pk]) for pk in touched) if s.is_complete]
    started = [
        by_entry[pk]
        for pk in touched
        if min((v.acquired_on or v.created_at.date()) for v in by_entry[pk].volumes.all() if v.owned and (v.acquired_on or v.created_at)) >= start
    ]
    covers = []
    catalog = {(cv.series_id, cv.number): cv for cv in CatalogVolume.objects.filter(series__in={e.series_id for _, e, _ in added}).exclude(cover_url="")}
    for when, e, v in sorted(added, key=lambda t: t[0]):
        cv = catalog.get((e.series_id, v.number))
        covers.append((e, v, cv.cover_url if cv else e.series.cover_url))
    top_read = series_read.most_common(1)[0] if series_read else None
    favorite = Review.objects.filter(user=user, updated_at__date__gte=start, updated_at__date__lt=end).select_related("series").order_by("-rating").first()
    return {
        "year": year,
        "month": month,
        "month_name": MONTHS[month - 1],
        "start": start,
        "added": len(added),
        "read": len(read),
        "spent": spent,
        "prev_spent": prev_spent,
        "spent_diff": spent - prev_spent,
        "hours": round(len(read) * MINUTES_PER_VOLUME / 60),
        "series_started": started,
        "series_completed": completed,
        "top_author": authors.most_common(1)[0] if authors else None,
        "top_read": (by_entry[top_read[0]], top_read[1]) if top_read else None,
        "favorite": favorite,
        "covers": covers[:24],
        # For the shareable image (same layout as the yearly one)
        "heading": f"Mi mes en manga · {year}",
        "big_label": MONTHS[month - 1][:3].upper(),
        "top_month": None,
    }


def _month_or_404(year, month):
    today = timezone.localdate()
    if year is None:
        # In the first days of a month, show the one that just ended.
        first = today.replace(day=1)
        target = first - timedelta(days=1) if today.day <= 5 else first
        return target.year, target.month
    if not (1 <= month <= 12) or date(year, month, 1) > today or year < 2000:
        raise Http404
    return year, month


@login_required
def month_review(request, year=None, month=None):
    year, month = _month_or_404(year, month)
    s = month_summary(request.user, year, month)
    prev = date(year, month, 1) - timedelta(days=1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return render(
        request,
        "collection/month_review.html",
        {"s": s, "prev": prev, "next": nxt if nxt <= timezone.localdate() else None},
    )


@login_required
def month_review_image(request, year, month):
    from django.http import HttpResponse

    from .year_card import build_year_card

    year, month = _month_or_404(year, month)
    png = build_year_card(request.user, month_summary(request.user, year, month))
    response = HttpResponse(png, content_type="image/png")
    if request.GET.get("descargar"):
        response["Content-Disposition"] = f'attachment; filename="mi-mes-en-manga-{year}-{month:02d}.png"'
    return response
