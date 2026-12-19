"""Fotos de compras: show off what you just bought; friends can like it."""

import io

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.db.models import Count, Exists, OuterRef
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST
from PIL import Image, ImageOps, UnidentifiedImageError

from collection.models import UserSeries

from .models import PostLike, PurchasePost, blocked_ids, can_view_collection

MAX_UPLOAD = 8 * 1024 * 1024
MAX_SIDE = 1600


class PostForm(forms.Form):
    image = forms.FileField(label="Foto")
    caption = forms.CharField(label="Nota", max_length=500, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    series = forms.IntegerField(required=False)
    shelf = forms.BooleanField(required=False)

    def clean_image(self):
        return validate_photo(self.cleaned_data["image"])


def validate_photo(upload):
    """Reject files that are too big or aren't images. Used by every photo upload."""
    if upload.size > MAX_UPLOAD:
        raise forms.ValidationError("La foto pesa demasiado (máximo 8 MB).")
    try:
        img = Image.open(upload)
        img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError):
        raise forms.ValidationError("Eso no parece una foto (usa JPG, PNG o WEBP).") from None
    return upload


def clean_photo(upload) -> ContentFile:
    """Re-encode the photo: rotated upright, at most 1600 px, JPEG, and without EXIF data (GPS, camera…)."""
    upload.seek(0)
    img = ImageOps.exif_transpose(Image.open(upload))
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=82, optimize=True)  # a fresh JPEG carries no EXIF
    return ContentFile(out.getvalue(), name="foto.jpg")


def visible_posts(viewer, owners):
    """Posts from these users that the viewer is allowed to see, with like counts."""
    allowed = [u.pk for u in owners if can_view_collection(viewer, u)]
    qs = (
        PurchasePost.objects.filter(user_id__in=allowed, hidden=False)
        .exclude(user_id__in=blocked_ids(viewer))
        .select_related("user", "series")
        .annotate(like_count=Count("likes"))
    )
    if viewer.is_authenticated:
        qs = qs.annotate(liked=Exists(PostLike.objects.filter(post=OuterRef("pk"), user=viewer)))
    return qs


@login_required
@require_POST
def post_create(request):
    form = PostForm(request.POST, request.FILES)
    back = request.POST.get("next") or "friends"
    if not form.is_valid():
        messages.error(request, next(iter(form.errors.values()))[0])
        return redirect(back)
    series = None
    if form.cleaned_data["series"]:
        entry = UserSeries.objects.filter(user=request.user, series_id=form.cleaned_data["series"]).select_related("series").first()
        series = entry.series if entry else None
    kind = PurchasePost.Kind.SHELF if form.cleaned_data["shelf"] else PurchasePost.Kind.PURCHASE
    post = PurchasePost(user=request.user, kind=kind, caption=form.cleaned_data["caption"].strip(), series=series)
    post.image.save("foto.jpg", clean_photo(form.cleaned_data["image"]), save=False)
    post.save()
    if kind == PurchasePost.Kind.SHELF and request.user.visibility != "public":
        messages.success(request, "Foto publicada. Para participar en la Estantería del mes tu colección tiene que ser pública (Ajustes).")
    else:
        messages.success(request, "Foto publicada. La verán quienes pueden ver tu colección.")
    return redirect(back if back.startswith("/") and not back.startswith("//") else "friends")


@login_required
@require_POST
def post_like(request, pk):
    post = get_object_or_404(PurchasePost, pk=pk, hidden=False)
    if not can_view_collection(request.user, post.user):
        return redirect("friends")
    like = PostLike.objects.filter(post=post, user=request.user).first()
    if like:
        like.delete()
    else:
        PostLike.objects.create(post=post, user=request.user)
    back = request.POST.get("next", "")
    return redirect(back if back.startswith("/") and not back.startswith("//") else "friends")


@login_required
@require_POST
def post_delete(request, pk):
    post = get_object_or_404(PurchasePost, pk=pk, user=request.user)
    post.image.delete(save=False)
    post.delete()
    messages.info(request, "Foto borrada.")
    return redirect("profile", username=request.user.username)
