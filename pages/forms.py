from django import forms

from .models import Feedback


class FeedbackForm(forms.ModelForm):
    website = forms.CharField(required=False, widget=forms.HiddenInput)  # honeypot against bots

    class Meta:
        model = Feedback
        fields = ["kind", "message", "email", "page_url"]
        widgets = {
            "message": forms.Textarea(attrs={"rows": 5, "placeholder": "Cuéntanos qué mejorarías, qué falla o qué dato está mal…"}),
            "page_url": forms.HiddenInput,
        }
        labels = {"email": "Tu email (opcional, por si necesitamos preguntarte)"}
