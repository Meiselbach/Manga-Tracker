from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import User


class SignupForm(UserCreationForm):
    email = forms.EmailField(label="Email", required=False, help_text="Opcional, para recuperar la cuenta.")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")
        labels = {"username": "Nombre de usuario"}
        help_texts = {"username": "Así te encontrarán tus amigos. Letras, números y @/./+/-/_"}


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("display_name", "bio", "email", "visibility", "show_prices", "show_notes")
        widgets = {"visibility": forms.RadioSelect}
