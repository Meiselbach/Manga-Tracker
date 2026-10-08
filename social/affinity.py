"""Afinidad: how alike two collections are, and what one friend could recommend to the other."""

import math
from dataclasses import dataclass, field

from collection.models import Review, UserSeries


@dataclass
class Affinity:
    percent: int
    common_series: int
    common_authors: list[str] = field(default_factory=list)
    suggestions: list = field(default_factory=list)  # their favourites that you don't have


def _authors(text: str) -> dict[str, str]:
    """«Kanehito Yamada, Tsukasa Abe» → {"kanehito yamada": "Kanehito Yamada", …}"""
    names = (n.strip() for n in (text or "").replace(" y ", ",").replace("/", ",").split(","))
    return {n.lower(): n for n in names if n}


def _profile(user):
    entries = list(UserSeries.objects.filter(user=user).select_related("series", "series__publisher"))
    works = {e.series.title.strip().lower(): e for e in entries}  # same work in another edition still counts
    authors = {}
    for e in entries:
        for key, name in _authors(e.series.author).items():
            authors.setdefault(key, name)
    ratings = dict(Review.objects.filter(user=user).values_list("series__title", "rating"))
    ratings = {t.strip().lower(): r for t, r in ratings.items()}
    return works, authors, ratings


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def affinity(user, other, suggestions: int = 4) -> Affinity:
    works_a, authors_a, ratings_a = _profile(user)
    works_b, authors_b, ratings_b = _profile(other)
    common = set(works_a) & set(works_b)
    score = 0.6 * _jaccard(set(works_a), set(works_b)) + 0.4 * _jaccard(set(authors_a), set(authors_b))
    rated_both = [t for t in common if t in ratings_a and t in ratings_b]
    if rated_both:  # agreeing on what you both rated counts for a quarter
        agreement = 1 - sum(abs(ratings_a[t] - ratings_b[t]) for t in rated_both) / (4 * len(rated_both))
        score = 0.75 * score + 0.25 * agreement
    # Overlaps between real collections are small numbers; the square root spreads them over 0–100.
    percent = min(99, round(100 * math.sqrt(score))) if score else 0

    def fav_score(title):
        entry = works_b[title]
        return (ratings_b.get(title, 0), entry.status == UserSeries.Status.COMPLETED, entry.volumes.filter(read=True).count())

    candidates = [t for t in works_b if t not in works_a and (ratings_b.get(t, 0) >= 4 or works_b[t].status == UserSeries.Status.COMPLETED)]
    picks = sorted(candidates, key=fav_score, reverse=True)[:suggestions]
    shared_authors = sorted({authors_a[a] for a in set(authors_a) & set(authors_b)})
    return Affinity(
        percent=percent,
        common_series=len(common),
        common_authors=shared_authors[:5],
        suggestions=[(works_b[t].series, ratings_b.get(t)) for t in picks],
    )
