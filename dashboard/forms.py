from django import forms
from django.contrib.auth import get_user_model
from tasks.models import Task

User = get_user_model()


class HokimTaskFilterForm(forms.Form):
    q = forms.CharField(
        label="Qidiruv",
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "Sarlavha, hudud yoki tavsif bo‘yicha qidirish..."}),
    )
    status = forms.ChoiceField(
        label="Holati",
        required=False,
        choices=[("", "Barcha holatlar")] + list(Task.Status.choices),
    )
    priority = forms.ChoiceField(
        label="Muhimligi",
        required=False,
        choices=[("", "Barcha muhimliklar")] + list(Task.Priority.choices),
    )
    assigned_to = forms.ModelChoiceField(
        label="O‘rinbosar",
        required=False,
        queryset=User.objects.none(),
        empty_label="Barcha o‘rinbosarlar",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        orinbosar_role = getattr(User.Roles, "ORINBOSAR", "orinbosar")
        self.fields["assigned_to"].queryset = (
            User.objects.filter(is_active=True, role=orinbosar_role)
            .order_by("first_name", "last_name", "username")
        )