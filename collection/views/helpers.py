"""Small helpers shared by several views."""

from ..catalog.base import variant_rank


def safe_next_url(request, fallback):
    target = request.POST.get("next") or request.GET.get("next") or ""
    return target if target.startswith("/") and not target.startswith("//") else fallback


def best_volume(qs):
    """Among catalogue volumes for the same number, prefer the regular edition."""
    return min(qs, key=lambda v: variant_rank(v.variant), default=None)
