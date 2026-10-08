from django.conf import settings
from django.utils.safestring import mark_safe

from .theme import accent_css


def site(request):
    user = getattr(request, "user", None)
    accent = getattr(user, "accent_color", "") if user and user.is_authenticated else ""
    return {
        # Safe: accent_css only emits CSS for a validated #RRGGBB value.
        "ACCENT_CSS": mark_safe(accent_css(accent)),
        "SITE_NAME": settings.SITE_NAME,
        "SITE_URL": settings.SITE_URL,
        "DONATION_URL": settings.DONATION_URL,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "PLAUSIBLE_DOMAIN": settings.PLAUSIBLE_DOMAIN,
        "GOOGLE_LOGIN_ENABLED": bool(settings.GOOGLE_CLIENT_ID),
        "LEGAL_OWNER": settings.LEGAL_OWNER,
        "LEGAL_ID": settings.LEGAL_ID,
        "LEGAL_ADDRESS": settings.LEGAL_ADDRESS,
    }
