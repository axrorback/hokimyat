from django import forms
from .models import AllowedPhoneNumber
from .service import PHONE_RE , normalize_uz_phone


class PhoneLoginForm(forms.Form):
    phone_number = forms.CharField(
        label="Telefon raqami",
        max_length=15,
        widget=forms.TextInput(attrs={"placeholder": "+998901234567", "autofocus": True}),
    )

    def clean_phone_number(self) -> str:
        phone = normalize_uz_phone(self.cleaned_data["phone_number"])
        if not PHONE_RE.match(phone):
            raise forms.ValidationError("Telefon raqamini +998XXXXXXXXX formatida kiriting.")

        allowed = AllowedPhoneNumber.objects.filter(phone_number=phone, is_active=True).first()
        if not allowed:
            raise forms.ValidationError("Ushbu telefon raqamiga tizimga kirish ruxsati berilmagan.")

        self.allowed_entry = allowed
        return phone


class OTPVerifyForm(forms.Form):
    code = forms.CharField(
        label="Tasdiqlash kodi (OTP)",
        max_length=6,
        min_length=6,
        widget=forms.TextInput(attrs={"placeholder": "123456", "inputmode": "numeric", "autofocus": True}),
    )

    def clean_code(self) -> str:
        code = self.cleaned_data["code"].strip()
        if not code.isdigit() or len(code) != 6:
            raise forms.ValidationError("6 xonali raqamli kod kiriting.")
        return code


class TelegramWebAppAuthForm(forms.Form):
    init_data = forms.CharField(widget=forms.HiddenInput())