from django.conf import settings


def site(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "SITE_URL": settings.SITE_URL,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "PLAUSIBLE_DOMAIN": settings.PLAUSIBLE_DOMAIN,
        "GOOGLE_LOGIN_ENABLED": bool(settings.GOOGLE_CLIENT_ID),
        "LEGAL_OWNER": settings.LEGAL_OWNER,
        "LEGAL_ID": settings.LEGAL_ID,
        "LEGAL_ADDRESS": settings.LEGAL_ADDRESS,
    }
