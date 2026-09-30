"""Accounts created or linked through Google come with a verified email and a real name."""

from allauth.socialaccount.signals import social_account_added, social_account_updated
from django.dispatch import receiver
from allauth.account.signals import user_signed_up


def _trust_google(user, sociallogin):
    changed = []
    data = sociallogin.account.extra_data if sociallogin else {}
    if data.get("email_verified") or data.get("verified_email"):
        if user.email and not user.email_verified:
            user.email_verified = True
            changed.append("email_verified")
    if not user.display_name and data.get("name"):
        user.display_name = data["name"][:60]
        changed.append("display_name")
    if changed:
        user.save(update_fields=changed)


@receiver(user_signed_up)
def on_signup(request, user, sociallogin=None, **kwargs):
    if sociallogin:
        _trust_google(user, sociallogin)


@receiver(social_account_added)
@receiver(social_account_updated)
def on_link(request, sociallogin, **kwargs):
    _trust_google(sociallogin.user, sociallogin)
