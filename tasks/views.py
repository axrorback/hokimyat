import base64
import json
from datetime import datetime
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views import View
from django.views.generic import CreateView, DetailView, FormView, ListView, TemplateView
from users.models import AllowedPhoneNumber, LoginOTP
from users.service import EskizSMSService, normalize_uz_phone, verify_telegram_webapp_init_data
from .forms import TaskCreateForm, TaskOfficeSubmitForm
from .models import Task, TaskPhotoEvidence, TaskSubmissionLog
from .services import notify_orinbosar_group_about_task, user_can_work_on_task

User = get_user_model()


class HokimRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    raise_exception = True

    def __init__(self):
        self.request = None

    def test_func(self) -> bool:
        user = self.request.user
        hokim_role = getattr(User.Roles, "HOKIM", "hokim")
        return bool(user.is_authenticated and user.is_active and user.role == hokim_role)

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return super().handle_no_permission()
        raise PermissionDenied("Faqat HOKIM rolidagi foydalanuvchi topshiriq yarata oladi.")


class TaskCreateView(HokimRequiredMixin, CreateView):
    model = Task
    form_class = TaskCreateForm
    template_name = "tasks/task_form.html"
    success_url = reverse_lazy("tasks:list")

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        notified = notify_orinbosar_group_about_task(self.object)
        if notified:
            messages.success(self.request, f"«{self.object.title}» yaratildi va o‘rinbosar TG guruhiga yuborildi.")
        else:
            messages.warning(self.request, f"«{self.object.title}» yaratildi, ammo TG guruhga yuborishni tekshiring.")
        return response


class TaskListView(LoginRequiredMixin, ListView):
    model = Task
    template_name = "tasks/task_list.html"
    context_object_name = "tasks"

    def get_queryset(self):
        user = self.request.user
        hokim_role = getattr(User.Roles, "HOKIM", "hokim")
        qs = Task.objects.select_related("created_by", "assigned_to", "tg_group")
        if user.role == hokim_role:
            return qs
        return qs.filter(
            Q(assigned_to=user)
            | Q(tg_group__members=user)
            | Q(created_by=user)
        ).distinct()

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        hokim_role = getattr(User.Roles, "HOKIM", "hokim")
        ctx["can_create_task"] = self.request.user.role == hokim_role
        return ctx


class TaskDetailView(LoginRequiredMixin, DetailView):
    model = Task
    template_name = "tasks/task_detail.html"
    context_object_name = "task"

    def get_queryset(self):
        user = self.request.user
        hokim_role = getattr(User.Roles, "HOKIM", "hokim")
        qs = Task.objects.select_related("created_by", "assigned_to", "submitted_by", "tg_group").prefetch_related(
            "photos__uploaded_by", "submission_logs__submitted_by"
        )
        if user.role == hokim_role:
            return qs
        return qs.filter(Q(assigned_to=user) | Q(tg_group__members=user) | Q(created_by=user)).distinct()


class TaskEvidenceWebAppView(TemplateView):
    """Guruhdagi xodimlar WebApp orqali kirib, real-time kamera bilan rasm biriktiradigan sahifa."""
    template_name = "tasks/webapp_camera.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        task_id = self.request.GET.get("task")
        ctx["task"] = Task.objects.filter(pk=task_id).first() if task_id else None
        return ctx


class TaskPhotoUploadApiView(View):
    """
    WebApp dan initData + bir nechta real-time kamera rasmi + GPS + vaqtni qabul qiladi.
    Foydalanuvchini auth qiladi, AllowedPhoneNumber va TG guruh a'zoligini tekshiradi,
    progressni qisman (40%) ga ko'taradi.
    """

    def _authenticate_from_request(self, request, init_data: str, raw_phone: str):
        tg_id = None
        if init_data:
            parsed = verify_telegram_webapp_init_data(init_data, settings.TELEGRAM_BOT_TOKEN)
            if not parsed or "user_obj" not in parsed:
                return None, None, "Telegram initData yaroqsiz."
            tg_user = parsed["user_obj"]
            tg_id = str(tg_user.get("id", "")).strip()
            phone = normalize_uz_phone(raw_phone or tg_user.get("phone_number") or "")

            user = User.objects.filter(telegram_id=tg_id, is_active=True).first()
            if not user and phone:
                user = User.objects.filter(phone_number=phone, is_active=True).first()
            if not user:
                return None, tg_id, "Foydalanuvchi tizimda topilmadi."

            allowed = AllowedPhoneNumber.objects.filter(
                phone_number=normalize_uz_phone(user.phone_number), is_active=True
            ).first()
            if not allowed:
                return None, tg_id, "Telefon raqamingizga tizim ruxsati yo‘q."

            if tg_id and user.telegram_id != tg_id:
                user.telegram_id = tg_id
                user.save(update_fields=["telegram_id"])

            if not request.user.is_authenticated or request.user.pk != user.pk:
                login(request, user)
            return user, tg_id, ""

        if request.user.is_authenticated:
            return request.user, request.user.telegram_id, ""

        return None, None, "Avtorizatsiya ma’lumotlari topilmadi."

    def post(self, request, *args, **kwargs):
        try:
            payload = json.loads(request.body.decode("utf-8"))
        except Exception:
            return JsonResponse({"ok": False, "error": "Noto‘g‘ri JSON format."}, status=400)

        task_id = payload.get("task_id")
        init_data = payload.get("init_data", "")
        raw_phone = payload.get("phone_number", "")
        photos_data = payload.get("photos") or []

        if not task_id or not photos_data:
            return JsonResponse({"ok": False, "error": "Topshiriq ID yoki kamida bitta rasm talab qilinadi."}, status=400)

        task = get_object_or_404(Task, pk=task_id)
        user, tg_id, auth_err = self._authenticate_from_request(request, init_data, raw_phone)
        if auth_err:
            return JsonResponse({"ok": False, "error": auth_err}, status=403)

        allowed_work, work_err = user_can_work_on_task(user, task, tg_user_id=tg_id)
        if not allowed_work:
            return JsonResponse({"ok": False, "error": work_err}, status=403)

        created_count = 0
        for idx, item in enumerate(photos_data):
            data_url = item.get("image_base64", "")
            if "," in data_url:
                _, b64_str = data_url.split(",", 1)
            else:
                b64_str = data_url

            if not b64_str:
                continue

            try:
                img_bytes = base64.b64decode(b64_str)
            except Exception:
                continue

            captured_raw = item.get("captured_at")
            captured_dt = parse_datetime(captured_raw) if isinstance(captured_raw, str) else None
            if captured_dt and timezone.is_naive(captured_dt):
                captured_dt = timezone.make_aware(captured_dt)

            file_name = f"task_{task.pk}_{user.pk}_{int(timezone.now().timestamp())}_{idx}.jpg"
            TaskPhotoEvidence.objects.create(
                task=task,
                uploaded_by=user,
                image=ContentFile(img_bytes, name=file_name),
                latitude=item.get("latitude"),
                longitude=item.get("longitude"),
                accuracy_meters=item.get("accuracy"),
                captured_at=captured_dt or timezone.now(),
                is_live_camera=bool(item.get("is_live_camera", True)),
                caption=item.get("caption", "")[:255],
            )
            created_count += 1

        if created_count == 0:
            return JsonResponse({"ok": False, "error": "Yaroqli rasm fayllari topilmadi."}, status=400)

        task.recalculate_partial_progress(partial_target=40)
        return JsonResponse(
            {
                "ok": True,
                "uploaded_photos": created_count,
                "progress": task.progress,
                "status": task.status,
            }
        )


class RequestTaskSubmitOTPView(LoginRequiredMixin, View):
    """Ofisda 100% topshirishdan oldin foydalanuvchi raqamiga Eskiz SMS orqali OTP yuboradi."""

    def post(self, request, pk, *args, **kwargs):
        task = get_object_or_404(Task, pk=pk)
        can_work, err = user_can_work_on_task(request.user, task)
        if not can_work:
            return JsonResponse({"ok": False, "error": err}, status=403)

        phone = normalize_uz_phone(request.user.phone_number)
        if not phone:
            return JsonResponse({"ok": False, "error": "Profil telefon raqami topilmadi."}, status=400)

        otp_obj = LoginOTP.issue_code(phone_number=phone, ttl_seconds=180)
        sent = EskizSMSService().send_otp(phone_number=phone, code=otp_obj.code)
        if not sent:
            otp_obj.is_used = True
            otp_obj.save(update_fields=["is_used"])
            return JsonResponse({"ok": False, "error": "SMS yuborishda xatolik yuz berdi."}, status=502)

        return JsonResponse({"ok": True, "message": f"{phone} raqamiga tasdiqlash OTP kodi yuborildi."})


class TaskOfficeSubmitView(LoginRequiredMixin, FormView):
    """
    Kompyuter/ofis bosqichi:
    DOCX/PDF hujjat + batafsil tushuntirish + OTP tasdiq -> progress 100% va Hokimga yuborish.
    """

    template_name = "tasks/office_submit.html"
    form_class = TaskOfficeSubmitForm

    def dispatch(self, request, *args, **kwargs):
        self.task = get_object_or_404(Task, pk=kwargs["pk"])
        can_work, err = user_can_work_on_task(request.user, self.task)
        if not can_work:
            raise PermissionDenied(err)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["task"] = self.task
        return ctx

    def form_valid(self, form):
        phone = normalize_uz_phone(self.request.user.phone_number)
        code = form.cleaned_data["otp_code"]

        otp_obj = LoginOTP.objects.filter(phone_number=phone, is_used=False).order_by("-created_at").first()
        if not otp_obj or not otp_obj.can_verify():
            form.add_error("otp_code", "OTP kod muddati tugagan yoki urinishlar limiti oshgan.")
            return self.form_invalid(form)

        otp_obj.attempts += 1
        if otp_obj.code != code:
            otp_obj.save(update_fields=["attempts"])
            form.add_error("otp_code", "OTP kod noto‘g‘ri.")
            return self.form_invalid(form)

        otp_obj.is_used = True
        otp_obj.save(update_fields=["attempts", "is_used"])

        doc_file = form.cleaned_data["office_document"]
        summary = form.cleaned_data["office_summary"]

        self.task.office_document = doc_file
        self.task.office_summary = summary
        self.task.progress = 100
        self.task.status = Task.Status.READY_FOR_REVIEW
        self.task.submitted_by = self.request.user
        self.task.submitted_for_review_at = timezone.now()
        self.task.save()

        TaskSubmissionLog.objects.create(
            task=self.task,
            submitted_by=self.request.user,
            otp_verified=True,
            otp_code_used=code,
            office_summary_snapshot=summary,
            document_name=doc_file.name,
        )

        messages.success(
            self.request,
            f"Topshiriq 100% yakunlandi va {self.request.user} tomonidan OTP tasdiq bilan Hokimga yuborildi.",
        )
        return redirect("tasks:detail", pk=self.task.pk)