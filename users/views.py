from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.utils.crypto import get_random_string
from django.views import View
from django.views.generic import FormView, TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin
from .forms import OTPVerifyForm, PhoneLoginForm, TelegramWebAppAuthForm
from .models import AllowedPhoneNumber, LoginOTP
from .service import EskizSMSService, normalize_uz_phone, verify_telegram_webapp_init_data
import json

User = get_user_model()


class RoleRedirectMixin:
    def get_role_redirect_url(self, user) -> str:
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


class PhoneLoginView(FormView):
    template_name = "auth/login_phone.html"
    form_class = PhoneLoginForm
    success_url = reverse_lazy("auth:verify_otp")

    def form_valid(self, form):
        phone = form.cleaned_data["phone_number"]
        allowed = form.allowed_entry

        otp_obj = LoginOTP.issue_code(phone_number=phone, ttl_seconds=180)
        sms_service = EskizSMSService()
        sent = sms_service.send_otp(phone_number=phone, code=otp_obj.code)

        if not sent:
            otp_obj.is_used = True
            otp_obj.save(update_fields=["is_used"])
            form.add_error(None, "SMS yuborishda xatolik yuz berdi. Keyinroq qayta urinib ko‘ring.")
            return self.form_invalid(form)

        self.request.session["otp_phone"] = phone
        self.request.session["allowed_role"] = allowed.role or getattr(User.Roles, "YORDAMCHI", "yordamchi")
        messages.success(self.request, f"{phone} raqamiga 6 xonali tasdiqlash kodi yuborildi.")
        return super().form_valid(form)


class OTPVerifyView(RoleRedirectMixin, FormView):
    template_name = "auth/verify_otp.html"
    form_class = OTPVerifyForm

    def dispatch(self, request, *args, **kwargs):
        if not request.session.get("otp_phone"):
            return redirect("auth:login_phone")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        phone = self.request.session["otp_phone"]
        code = form.cleaned_data["code"]

        allowed = AllowedPhoneNumber.objects.filter(phone_number=phone, is_active=True).first()
        if not allowed:
            form.add_error(None, "Raqamga berilgan ruxsat bekor qilingan.")
            return self.form_invalid(form)

        otp_obj = LoginOTP.objects.filter(phone_number=phone, is_used=False).order_by("-created_at").first()
        if not otp_obj or not otp_obj.can_verify():
            form.add_error("code", "Kod muddati tugagan yoki urinishlar soni oshib ketgan. Qayta yuboring.")
            return self.form_invalid(form)

        otp_obj.attempts += 1
        if otp_obj.code != code:
            otp_obj.save(update_fields=["attempts"])
            qolgan = max(0, otp_obj.max_attempts - otp_obj.attempts)
            form.add_error("code", f"Kod noto‘g‘ri. Qolgan urinishlar: {qolgan}")
            return self.form_invalid(form)

        otp_obj.is_used = True
        otp_obj.save(update_fields=["attempts", "is_used"])

        target_role = allowed.role or self.request.session.get("allowed_role") or getattr(User.Roles, "YORDAMCHI", "yordamchi")
        user = User.objects.filter(phone_number=phone).first()
        if not user:
            # AbstractUser da username majburiy bo'lgani uchun unikal username beriladi
            base_username = f"u_{phone.lstrip('+')}"
            username = base_username
            while User.objects.filter(username=username).exists():
                username = f"{base_username}_{get_random_string(4)}"

            user = User.objects.create_user(
                username=username,
                phone_number=phone,
                role=target_role,
                is_active=True,
            )
        else:
            if not user.is_active:
                form.add_error(None, "Foydalanuvchi hisobi faol emas.")
                return self.form_invalid(form)
            if allowed.role and user.role != allowed.role:
                user.role = allowed.role
                user.save(update_fields=["role"])

        self.request.session.pop("otp_phone", None)
        self.request.session.pop("allowed_role", None)

        login(self.request, user)
        return redirect(self.get_role_redirect_url(user))


class TelegramWebAppPageView(TemplateView):
    """Telegram WebApp ichida ochiladigan sahifa (initData ni avtomatik yuboradi)."""
    template_name = "auth/tg_webapp_login.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["tg_form"] = TelegramWebAppAuthForm()
        return ctx


class TelegramWebAppLoginView(RoleRedirectMixin, View):
    """
    Telegram WebApp initData orqali OTP-siz login:
    1) HMAC-SHA256 bilan initData haqiqiyligini tekshiradi.
    2) tg_user['id'] (yoki kelgan phone_number) orqali CustomUser ni topadi.
    3) AllowedPhoneNumber jadvalida raqam faol ekanligini tekshiradi.
    4) login(request, user) qilib, role bo'yicha redirect URL qaytaradi.
    """

    def post(self, request, *args, **kwargs):
        init_data = request.POST.get("init_data") or ""
        parsed = verify_telegram_webapp_init_data(init_data, settings.TELEGRAM_BOT_TOKEN)
        if not parsed or "user_obj" not in parsed:
            return JsonResponse({"ok": False, "error": "Telegram initData yaroqsiz."}, status=400)

        tg_user = parsed["user_obj"]
        tg_id = str(tg_user.get("id", "")).strip()
        raw_phone = tg_user.get("phone_number") or request.POST.get("phone_number") or ""
        phone = normalize_uz_phone(raw_phone) if raw_phone else ""

        user = None
        if tg_id:
            user = User.objects.filter(telegram_id=tg_id, is_active=True).first()
        if not user and phone:
            user = User.objects.filter(phone_number=phone, is_active=True).first()

        if not user:
            return JsonResponse(
                {"ok": False, "error": "Telegram akkauntingiz tizimdagi foydalanuvchiga biriktirilmagan."},
                status=403,
            )

        user_phone = normalize_uz_phone(user.phone_number)
        allowed = AllowedPhoneNumber.objects.filter(phone_number=user_phone, is_active=True).first()
        if not allowed:
            return JsonResponse(
                {"ok": False, "error": "Telefon raqamingizga tizimga kirish ruxsati berilmagan."},
                status=403,
            )

        if tg_id and user.telegram_id != tg_id:
            user.telegram_id = tg_id
            user.save(update_fields=["telegram_id"])

        if allowed.role and user.role != allowed.role:
            user.role = allowed.role
            user.save(update_fields=["role"])

        login(request, user)
        return JsonResponse({"ok": True, "redirect_url": self.get_role_redirect_url(user)})


class ResendOTPView(View):
    def post(self, request, *args, **kwargs):
        phone = request.session.get("otp_phone")
        if not phone:
            return redirect("auth:login_phone")

        allowed = AllowedPhoneNumber.objects.filter(phone_number=phone, is_active=True).first()
        if not allowed:
            messages.error(request, "Ushbu raqamga kirish ruxsati bekor qilingan.")
            return redirect("auth:login_phone")

        otp_obj = LoginOTP.issue_code(phone_number=phone, ttl_seconds=180)
        sent = EskizSMSService().send_otp(phone_number=phone, code=otp_obj.code)
        if not sent:
            otp_obj.is_used = True
            otp_obj.save(update_fields=["is_used"])
            messages.error(request, "SMS qayta yuborishda xatolik yuz berdi.")
            return redirect("auth:verify_otp")

        messages.success(request, "Yangi tasdiqlash kodi yuborildi.")
        return redirect("auth:verify_otp")


class ProfileView(LoginRequiredMixin, TemplateView):
    """Foydalanuvchi profil sahifasi va Telegram ulash holati."""
    template_name = "auth/profile.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        ctx["profile_user"] = user
        ctx["is_telegram_linked"] = bool(user.telegram_id)
        ctx["tg_form"] = TelegramWebAppAuthForm()
        return ctx


class LinkTelegramPageView(LoginRequiredMixin, TemplateView):
    """Telegram WebApp ichida ochilib, joriy userga telegram_id ni ulaydigan sahifa."""
    template_name = "auth/link_telegram.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["tg_form"] = TelegramWebAppAuthForm()
        return ctx


class LinkTelegramApiView(LoginRequiredMixin, View):
    """Telegram initData ni tekshirib, telegram_id ni joriy login qilgan userga biriktiradi."""

    def post(self, request, *args, **kwargs):
        init_data = request.POST.get("init_data")
        if not init_data and request.body:
            try:
                body = json.loads(request.body.decode("utf-8"))
                init_data = body.get("init_data", "")
            except Exception:
                init_data = ""

        parsed = verify_telegram_webapp_init_data(init_data or "", settings.TELEGRAM_BOT_TOKEN)
        if not parsed or "user_obj" not in parsed:
            return JsonResponse({"ok": False, "error": "Telegram initData yaroqsiz yoki topilmadi."}, status=400)

        tg_user = parsed["user_obj"]
        tg_id = str(tg_user.get("id", "")).strip()
        if not tg_id:
            return JsonResponse({"ok": False, "error": "Telegram ID aniqlanmadi."}, status=400)

        # Ushbu telegram_id boshqa faol userga biriktirilganligini tekshirish
        existing = User.objects.filter(telegram_id=tg_id).exclude(pk=request.user.pk).first()
        if existing:
            return JsonResponse(
                {"ok": False, "error": "Bu Telegram akkaunt allaqachon boshqa foydalanuvchiga biriktirilgan."},
                status=400,
            )

        user = request.user
        user.telegram_id = tg_id
        user.save(update_fields=["telegram_id"])

        messages.success(request, f"Telegram akkauntingiz (ID: {tg_id}) muvaffaqiyatli ulandi.")
        return JsonResponse({"ok": True, "telegram_id": tg_id, "redirect_url": reverse_lazy("accounts:profile")})


class UnlinkTelegramView(LoginRequiredMixin, View):
    """Xohlaganda ulangan Telegram ID ni uzish."""

    def post(self, request, *args, **kwargs):
        user = request.user
        user.telegram_id = None
        user.save(update_fields=["telegram_id"])
        messages.info(request, "Telegram akkaunt uzildi.")
        return redirect("accounts:profile")