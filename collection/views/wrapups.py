"""«Tu año en manga» and «Mi mes en manga»: yearly and monthly wrap-ups with a shareable image."""

import re
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone

from ..models import CatalogVolume, Review, Volume
from ..stats import summarize, user_collection
from .reading import MINUTES_PER_VOLUME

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

    from ..year_card import build_year_card

    response = HttpResponse(build_year_card(request.user, year_summary(request.user, year)), content_type="image/png")
    if request.GET.get("descargar"):
        response["Content-Disposition"] = f'attachment; filename="mi-{year}-en-manga.png"'
    return response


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
    for _when, e, v in sorted(added, key=lambda t: t[0]):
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

    from ..year_card import build_year_card

    year, month = _month_or_404(year, month)
    png = build_year_card(request.user, month_summary(request.user, year, month))
    response = HttpResponse(png, content_type="image/png")
    if request.GET.get("descargar"):
        response["Content-Disposition"] = f'attachment; filename="mi-mes-en-manga-{year}-{month:02d}.png"'
    return response
