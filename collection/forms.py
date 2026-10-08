from django import forms

from .importer import format_spec, parse_spec
from .models import Language, UserSeries, Volume


class SpecField(forms.CharField):
    """Free-text volume list such as «1-7, 9, 11-17»."""

    def clean(self, value):
        value = super().clean(value)
        try:
            return parse_spec(value or "")
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc


class SeriesEntryForm(forms.Form):
    series_id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    title = forms.CharField(label="Título", max_length=200)
    author = forms.CharField(label="Mangaka", max_length=200, required=False)
    publisher = forms.CharField(
        label="Editorial", max_length=80, required=False, widget=forms.TextInput(attrs={"list": "publishers"})
    )
    language = forms.ChoiceField(label="Idioma", choices=Language.choices, initial=Language.ES)
    total_volumes = forms.IntegerField(
        label="Tomos totales", min_value=1, max_value=999, required=False, help_text="Vacío si aún no se sabe."
    )
    cover_url = forms.URLField(label="URL de portada", required=False, assume_scheme="https")
    status = forms.ChoiceField(label="Estado", choices=UserSeries.Status.choices)
    price_per_volume = forms.DecimalField(label="Precio por tomo (€)", min_value=0, max_digits=7, decimal_places=2)
    owned = SpecField(
        label="Tomos que tengo",
        required=False,
        help_text="Ej.: 1-16 o 1-10, 12, 14",
        widget=forms.TextInput(attrs={"placeholder": "1-16", "inputmode": "numeric"}),
    )
    read = SpecField(
        label="Tomos leídos",
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "1-5", "inputmode": "numeric"}),
    )
    notes = forms.CharField(label="Notas", required=False, widget=forms.Textarea(attrs={"rows": 3}))

    IDENTITY_FIELDS = ("title", "author", "publisher", "language")

    def __init__(self, *args, entry: UserSeries | None = None, **kwargs):
        self.entry = entry
        if entry is not None and "initial" not in kwargs:
            s = entry.series
            vols = list(entry.volumes.all())
            kwargs["initial"] = {
                "series_id": s.pk,
                "title": s.title,
                "author": s.author,
                "publisher": s.publisher.name if s.publisher else "",
                "language": s.language,
                "total_volumes": s.total_volumes,
                "cover_url": s.cover_url,
                "status": entry.status,
                "price_per_volume": entry.price_per_volume,
                "owned": format_spec(v.number for v in vols if v.owned),
                "read": format_spec(v.number for v in vols if v.read),
                "notes": entry.notes,
            }
        super().__init__(*args, **kwargs)
        # A series shared with other collectors can't be renamed from one collection.
        if entry is not None and entry.series.user_entries.exclude(pk=entry.pk).exists():
            for name in self.IDENTITY_FIELDS:
                self.fields[name].disabled = True
                self.fields[name].help_text = "Compartida con otros coleccionistas."

    def clean(self):
        data = super().clean()
        total = data.get("total_volumes")
        for name in ("owned", "read"):
            numbers = data.get(name) or []
            if total and numbers and max(numbers) > total:
                self.add_error(name, f"Hay tomos por encima del total ({total}).")
        return data


class VolumeForm(forms.ModelForm):
    class Meta:
        model = Volume
        fields = ["owned", "read", "price_paid", "acquired_on", "comment", "gem"]
        widgets = {
            "acquired_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "comment": forms.Textarea(attrs={"rows": 4, "placeholder": "Edición con sobrecubierta, lo compré en el Salón…"}),
            "price_paid": forms.NumberInput(attrs={"step": "0.01", "placeholder": "Por defecto, el precio de la serie"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["gem"].choices = [("", "No, es un tomo normal"), *Volume.Gem.choices]


class BulkMarkForm(forms.Form):
    ACTIONS = [
        ("own", "Lo tengo"),
        ("unown", "No lo tengo"),
        ("read", "Leído"),
        ("unread", "No leído"),
    ]
    volumes = SpecField(label="Tomos", widget=forms.TextInput(attrs={"placeholder": "1-10", "inputmode": "numeric"}))
    action = forms.ChoiceField(label="Marcar como", choices=ACTIONS)


class ImportUploadForm(forms.Form):
    file = forms.FileField(label="Archivo Excel (.xlsx) o CSV", widget=forms.ClearableFileInput(attrs={"accept": ".xlsx,.csv"}))


class UnknownIsbnForm(forms.Form):
    """Details of a scanned book that isn't in the catalogue yet (pre-filled from Google Books / Open Library)."""

    isbn = forms.CharField(max_length=17)
    series_title = forms.CharField(label="Serie", max_length=200)
    number = forms.IntegerField(label="Tomo", min_value=1, max_value=999, required=False)
    author = forms.CharField(label="Mangaka", max_length=200, required=False)
    publisher = forms.CharField(label="Editorial", max_length=100, required=False)
    year = forms.IntegerField(label="Año", min_value=1950, max_value=2100, required=False)
    price = forms.DecimalField(label="PVP (€)", max_digits=7, decimal_places=2, min_value=0, required=False)
    cover_url = forms.URLField(max_length=500, required=False, assume_scheme="https")

    def clean_isbn(self):
        from .catalog.base import isbn13

        isbn = isbn13(self.cleaned_data["isbn"])
        if not isbn:
            raise forms.ValidationError("el ISBN no es válido.")
        return isbn

    def clean_cover_url(self):
        url = self.cleaned_data["cover_url"]
        return url if url.startswith("https://") else ""


class GemPhotoForm(forms.Form):
    gem_photo = forms.FileField(required=False)

    def clean_gem_photo(self):
        from social.posts import validate_photo

        upload = self.cleaned_data.get("gem_photo")
        return validate_photo(upload) if upload else None
