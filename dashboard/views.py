from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import redirect
from django.urls import reverse
from django.views import View
from django.views.generic import TemplateView

from tasks.models import OrinbosarGroup, Task
from .forms import HokimTaskFilterForm

User = get_user_model()


def resolve_role_redirect_url(user) -> str:
    hokim_role = getattr(User.Roles, "HOKIM", "hokim")
    orinbosar_role = getattr(User.Roles, "ORINBOSAR", "orinbosar")
    yordamchi_role = getattr(User.Roles, "YORDAMCHI", "yordamchi")

    default_map = {
        hokim_role: "dashboard:hokim",
        orinbosar_role: "dashboard:orinbosar",
        yordamchi_role: "dashboard:yordamchi",
    }
    role_map = getattr(settings, "ROLE_REDIRECT_MAP", default_map)
    target = role_map.get(getattr(user, "role", None), "dashboard:hokim")

    try:
        return reverse(target)
    except Exception:
        return target


class RootEntryView(View):
    """Asosiy sahifa (/): login qilgan bo'lsa role bo'yicha yo'naltiradi, aks holda kirish sahifasini ko'rsatadi."""

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_active:
            return redirect(resolve_role_redirect_url(request.user))
        return TemplateView.as_view(template_name="dashboard/landing.html")(request, *args, **kwargs)


class RoleRedirectView(LoginRequiredMixin, View):
    """Login dan keyin foydalanuvchini roliga qarab yo'naltiruvchi view."""

    def get(self, request, *args, **kwargs):
        return redirect(resolve_role_redirect_url(request.user))


class HokimOnlyMixin(LoginRequiredMixin, UserPassesTestMixin):
    raise_exception = True

    def test_func(self) -> bool:
        user = self.request.user
        hokim_role = getattr(User.Roles, "HOKIM", "hokim")
        return bool(user.is_authenticated and user.is_active and user.role == hokim_role)

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return super().handle_no_permission()
        raise PermissionDenied("Ushbu dashboard faqat HOKIM roli uchun mo‘ljallangan.")


class HokimDashboardView(HokimOnlyMixin, TemplateView):
    template_name = "dashboard/hokim_dashboard.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        filter_form = HokimTaskFilterForm(self.request.GET or None)

        tasks_qs = (
            Task.objects.select_related("created_by", "assigned_to", "submitted_by", "tg_group")
            .prefetch_related("photos", "submission_logs")
            .order_by("-created_at")
        )

        if filter_form.is_valid():
            q = (filter_form.cleaned_data.get("q") or "").strip()
            status = filter_form.cleaned_data.get("status")
            priority = filter_form.cleaned_data.get("priority")
            assigned_to = filter_form.cleaned_data.get("assigned_to")

            if q:
                tasks_qs = tasks_qs.filter(
                    Q(title__icontains=q)
                    | Q(description__icontains=q)
                    | Q(location_area__icontains=q)
                    | Q(assigned_to__first_name__icontains=q)
                    | Q(assigned_to__last_name__icontains=q)
                )
            if status:
                tasks_qs = tasks_qs.filter(status=status)
            if priority:
                tasks_qs = tasks_qs.filter(priority=priority)
            if assigned_to:
                tasks_qs = tasks_qs.filter(assigned_to=assigned_to)

        stats = Task.objects.aggregate(
            total=Count("id"),
            in_progress=Count("id", filter=Q(status=Task.Status.IN_PROGRESS)),
            ready_for_review=Count("id", filter=Q(status=Task.Status.READY_FOR_REVIEW)),
            approved=Count("id", filter=Q(status=Task.Status.APPROVED)),
        )

        orinbosar_role = getattr(User.Roles, "ORINBOSAR", "orinbosar")
        yordamchi_role = getattr(User.Roles, "YORDAMCHI", "yordamchi")

        groups = (
            OrinbosarGroup.objects.filter(is_active=True)
            .select_related("orinbosar")
            .prefetch_related("members")
            .annotate(tasks_count=Count("tasks"))
        )
        orinbosarlar = User.objects.filter(is_active=True, role=orinbosar_role).order_by("first_name", "last_name")
        yordamchilar = User.objects.filter(is_active=True, role=yordamchi_role).order_by("first_name", "last_name")

        ctx.update(
            {
                "filter_form": filter_form,
                "tasks": tasks_qs,
                "stats": stats,
                "groups": groups,
                "orinbosarlar": orinbosarlar,
                "yordamchilar": yordamchilar,
            }
        )
        return ctx


class OrinbosarDashboardView(LoginRequiredMixin, TemplateView):
    template_name = "dashboard/role_home.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        ctx["role_title"] = "O‘rinbosar paneli"
        ctx["tasks"] = (
            Task.objects.filter(Q(assigned_to=user) | Q(tg_group__members=user))
            .select_related("created_by", "assigned_to", "tg_group")
            .distinct()
        )
        return ctx


class YordamchiDashboardView(LoginRequiredMixin, TemplateView):
    template_name = "dashboard/role_home.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        ctx["role_title"] = "Yordamchi paneli"
        ctx["tasks"] = (
            Task.objects.filter(Q(assigned_to=user) | Q(tg_group__members=user))
            .select_related("created_by", "assigned_to", "tg_group")
            .distinct()
        )
        return ctx