from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User
from .theme import DEFAULT_ACCENT


class SignupForm(UserCreationForm):
    email = forms.EmailField(label="Email", help_text="Para verificar tu cuenta y recuperar la contraseña. No lo mostramos.")
    accept_terms = forms.BooleanField(
        label="He leído y acepto el aviso legal y la política de privacidad",
        error_messages={"required": "Tienes que aceptarlos para crear la cuenta."},
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")
        labels = {"username": "Nombre de usuario"}
        help_texts = {"username": "Así te encontrarán tus amigos. Letras, números y @/./+/-/_"}

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Ya hay una cuenta con ese email. ¿Has olvidado la contraseña?")
        return email


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("display_name", "bio", "email", "visibility", "show_prices", "show_notes", "email_notifications", "accent_color", "monthly_budget")
        widgets = {"visibility": forms.RadioSelect, "accent_color": forms.TextInput(attrs={"type": "color"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # A colour input can't be empty, so it shows the default blue when the user hasn't picked one.
        self.initial["accent_color"] = self.instance.accent_color or DEFAULT_ACCENT
        self.fields["accent_color"].help_text = ""

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if email and User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ese email ya lo usa otra cuenta.")
        return email

    def clean_accent_color(self):
        color = self.cleaned_data["accent_color"].lower()
        return "" if color == DEFAULT_ACCENT else color


class LoginForm(AuthenticationForm):
    username = forms.CharField(label="Usuario o email", max_length=254)


class DeleteAccountForm(forms.Form):
    password = forms.CharField(label="Tu contraseña", widget=forms.PasswordInput)
    confirm = forms.CharField(label="Escribe BORRAR para confirmar")

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        if not user.has_usable_password():  # accounts created with Google have no password
            self.fields["password"].required = False

    def clean_password(self):
        if self.user.has_usable_password() and not self.user.check_password(self.cleaned_data["password"]):
            raise forms.ValidationError("La contraseña no es correcta.")
        return self.cleaned_data["password"]

    def clean_confirm(self):
        if self.cleaned_data["confirm"].strip().upper() != "BORRAR":
            raise forms.ValidationError("Escribe BORRAR en mayúsculas.")
        return self.cleaned_data["confirm"]

