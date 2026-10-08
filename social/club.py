"""Club MangaShelf: one short read a month and a spoiler-free chat at the end of it."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from collection.models import CatalogVolume, UserSeries

from .models import ClubMember, ClubMessage, ClubPick, blocked_ids


def current_pick():
    return ClubPick.objects.filter(month=timezone.localdate().replace(day=1)).select_related("series", "series__publisher").first()


@login_required
def club(request, pk=None):
    pick = get_object_or_404(ClubPick.objects.select_related("series", "series__publisher"), pk=pk) if pk else current_pick()
    archive = ClubPick.objects.select_related("series").exclude(pk=getattr(pick, "pk", None))[:12]
    if not pick:
        return render(request, "social/club.html", {"pick": None, "archive": archive})
    today = timezone.localdate()
    member = ClubMember.objects.filter(pick=pick, user=request.user).first()
    chat_open = today >= pick.chat_opens or pick.month < today.replace(day=1)
    can_chat = chat_open and member is not None and member.finished
    chat = []
    if can_chat:
        chat = pick.messages.filter(hidden=False).exclude(user_id__in=blocked_ids(request.user)).select_related("user")
    volumes = list(CatalogVolume.objects.filter(series=pick.series, variant="").order_by("number", "price")[: pick.volumes * 2])
    first_by_number = {}
    for v in volumes:
        first_by_number.setdefault(v.number, v)
    ctx = {
        "pick": pick,
        "archive": archive,
        "member": member,
        "members": pick.members.count(),
        "finished": pick.members.filter(finished=True).count(),
        "chat_open": chat_open,
        "can_chat": can_chat,
        "chat": chat,
        "volumes": list(first_by_number.values()),
        "owned": UserSeries.objects.filter(user=request.user, series=pick.series).first(),
    }
    return render(request, "social/club.html", ctx)


@login_required
@require_POST
def club_join(request, pk):
    pick = get_object_or_404(ClubPick, pk=pk)
    action = request.POST.get("action")
    member, created = ClubMember.objects.get_or_create(pick=pick, user=request.user)
    if action == "leave":
        member.delete()
        messages.info(request, "Has salido del club de este mes.")
    elif action == "finished":
        member.finished = True
        member.save(update_fields=["finished"])
        messages.success(request, "¡Terminado! Cuando se abra el chat podrás comentarlo con el resto.")
    elif created:
        messages.success(request, f"Te has apuntado al club: {pick.series.title}.")
    return redirect("club_pick", pk=pick.pk)


@login_required
@require_POST
def club_post(request, pk):
    pick = get_object_or_404(ClubPick, pk=pk)
    member = ClubMember.objects.filter(pick=pick, user=request.user, finished=True).first()
    today = timezone.localdate()
    chat_open = today >= pick.chat_opens or pick.month < today.replace(day=1)
    text = request.POST.get("text", "").strip()[:2000]
    if member and chat_open and text:
        ClubMessage.objects.create(pick=pick, user=request.user, text=text)
    return redirect(f"{pick_url(pick)}#chat")


def pick_url(pick):
    from django.urls import reverse

    return reverse("club_pick", args=[pick.pk])
