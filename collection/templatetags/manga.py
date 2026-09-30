from decimal import Decimal

from django import template

register = template.Library()

STATUS_CLASS = {"in_progress": "st-progress", "ongoing": "st-ongoing", "completed": "st-done", "dropped": "st-dropped"}
LANG_BADGE = {"es": "", "ca": "CAT", "en": "EN", "fr": "FR", "de": "DE", "it": "IT", "ja": "JP", "other": "·"}


@register.filter
def euro(value, decimals=2):
    """3183.71 → «3.183,71 €» (Spanish formatting)."""
    if value in (None, ""):
        return "—"
    amount = Decimal(str(value)).quantize(Decimal(1) if int(decimals) == 0 else Decimal("0.01"))
    whole, _, frac = f"{abs(amount):,.{int(decimals)}f}".partition(".")
    text = whole.replace(",", ".") + ("," + frac if frac else "")
    return ("-" if amount < 0 else "") + text + " €"


@register.filter
def status_class(value):
    return STATUS_CLASS.get(value, "")


@register.filter
def lang_badge(value):
    return LANG_BADGE.get(value, "")


@register.filter
def get_item(mapping, key):
    return mapping.get(key, 0) if mapping else 0


@register.filter
def status_bg(value):
    return STATUS_CLASS.get(value, "").replace("st-", "bg-")


@register.filter
def thumb(url, width=400):
    """Ask image CDNs that support it (Shopify) for a smaller rendition."""
    if not url:
        return ""
    if "cdn.shopify.com" in url or "/cdn/shop/" in url:
        return f"{url}{'&' if '?' in url else '?'}width={width}"
    return url


@register.filter
def split_authors(value):
    """«Kanehito Yamada, Tsukasa Abe» → ["Kanehito Yamada", "Tsukasa Abe"]."""
    import re

    return [a.strip() for a in re.split(r",|&| y ", value or "") if a.strip()]
