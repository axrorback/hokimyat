from django.urls import path
from .views import (
    OTPVerifyView,
    PhoneLoginView,
    TelegramWebAppLoginView,
    TelegramWebAppPageView,
    ProfileView,
    LinkTelegramPageView,
    LinkTelegramApiView,
    UnlinkTelegramView,
)

app_name = "auth"

urlpatterns = [
    path("login/", PhoneLoginView.as_view(), name="login_phone"),
    path("login/verify/", OTPVerifyView.as_view(), name="verify_otp"),
    path("tg-login/", TelegramWebAppPageView.as_view(), name="tg_webapp_page"),
    path("tg-login/auth/", TelegramWebAppLoginView.as_view(), name="tg_webapp_auth"),
    path("login/resend-otp/", PhoneLoginView.as_view(), name="resend_otp"),
    path("profile/", ProfileView.as_view(), name="profile"),
    path("profile/link-telegram/", LinkTelegramPageView.as_view(), name="link_telegram"),
    path("profile/link-telegram/api/", LinkTelegramApiView.as_view(), name="link_telegram_api"),
    path("profile/unlink-telegram/", UnlinkTelegramView.as_view(), name="unlink_telegram"),
]