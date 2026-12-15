from django.urls import path
from .views import (
    OTPVerifyView,
    PhoneLoginView,
    TelegramWebAppLoginView,
    TelegramWebAppPageView,
)

app_name = "auth"

urlpatterns = [
    path("login/", PhoneLoginView.as_view(), name="login_phone"),
    path("login/verify/", OTPVerifyView.as_view(), name="verify_otp"),
    path("tg-login/", TelegramWebAppPageView.as_view(), name="tg_webapp_page"),
    path("tg-login/auth/", TelegramWebAppLoginView.as_view(), name="tg_webapp_auth"),
    path("login/resend-otp/", PhoneLoginView.as_view(), name="resend_otp")
]