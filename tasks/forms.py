from django import forms
from django.contrib.auth import get_user_model
from .models import Task

User = get_user_model()


class TaskCreateForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = ["title", "description", "location_area", "assigned_to", "priority", "deadline"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Topshiriq sarlavhasi"}),
            "description": forms.Textarea(attrs={"rows": 3, "placeholder": "Topshiriq mazmuni..."}),
            "location_area": forms.TextInput(attrs={"placeholder": "Masalan: 4-mahalla, Mustaqillik ko‘chasi"}),
            "deadline": forms.DateTimeInput(attrs={"type": "datetime-local"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        orinbosar_role = getattr(User.Roles, "ORINBOSAR", "orinbosar")
        self.fields["assigned_to"].queryset = (
            User.objects.filter(is_active=True, role=orinbosar_role)
            .order_by("first_name", "last_name", "username")
        )
        self.fields["assigned_to"].empty_label = "— O‘rinbosarni tanlang —"


class TaskOfficeSubmitForm(forms.Form):
    office_document = forms.FileField(
        label="Hisobot hujjati (DOCX yoki PDF)",
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.docx"}),
    )
    office_summary = forms.CharField(
        label="Batafsil tushuntirish",
        widget=forms.Textarea(attrs={"rows": 5, "placeholder": "Bajarilgan ishlar yuzasidan batafsil ma’lumot..."}),
    )
    otp_code = forms.CharField(
        label="Tasdiqlash OTP kodi",
        max_length=6,
        min_length=6,
        widget=forms.TextInput(attrs={"placeholder": "123456", "inputmode": "numeric"}),
    )

    def clean_office_document(self):
        doc = self.cleaned_data["office_document"]
        ext = (doc.name.rsplit(".", 1)[-1] if "." in doc.name else "").lower()
        if ext not in {"pdf", "docx"}:
            raise forms.ValidationError("Faqat .pdf yoki .docx formatdagi hujjat yuklash mumkin.")
        return doc

    def clean_otp_code(self):
        code = self.cleaned_data["otp_code"].strip()
        if not code.isdigit() or len(code) != 6:
            raise forms.ValidationError("6 xonali raqamli OTP kod kiriting.")
        return code