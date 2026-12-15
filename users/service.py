
import hashlib
import hmac
import json
import re

from urllib.parse import parse_qsl

from django.conf import settings
from eskiz import EskizSMS


PHONE_RE = re.compile(r"^\+?998\d{9}$")


def normalize_uz_phone(raw_phone: str) -> str:
    digits = re.sub(r"\D", "", raw_phone or "")

    if digits.startswith("998") and len(digits) == 12:
        return f"+{digits}"

    if len(digits) == 9:
        return f"+998{digits}"

    return (raw_phone or "").strip()


class EskizSMSService:

    def send_otp(self, phone_number: str, code: str) -> bool:
        """
        Eskiz SDK orqali OTP SMS yuborish.
        """

        eskiz_phone = re.sub(r"\D", "", phone_number)

        if not re.fullmatch(r"998\d{9}", eskiz_phone):
            return False

        message = (
            f"Qorakol tumani hokimligida jarayonni tasdiqlash kodi: {code}. Kodni hech kimga bermang"
        )

        try:
            with EskizSMS(
                email=settings.ESKIZ_EMAIL,
                password=settings.ESKIZ_PASSWORD,
            ) as client:

                result = client.sms.send(
                    mobile_phone=eskiz_phone,
                    message=message,
                    from_whom=getattr(
                        settings,
                        "ESKIZ_FROM",
                        "4546",
                    ),
                )

                return bool(result.id)

        except Exception:
            return False


def verify_telegram_webapp_init_data(init_data: str,bot_token: str,) -> dict | None:

    if not init_data or not bot_token:
        return None

    parsed = dict(parse_qsl(init_data, keep_blank_values=True))

    received_hash = parsed.pop("hash", None)

    if not received_hash:
        return None

    data_check_string = "\n".join(
        f"{k}={v}" for k, v in sorted(parsed.items())
    )

    secret_key = hmac.new(
        b"WebAppData",
        bot_token.encode("utf-8"),
        hashlib.sha256,
    ).digest()

    computed_hash = hmac.new(
        secret_key,
        data_check_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(computed_hash, received_hash):
        return None

    user_raw = parsed.get("user")

    if user_raw:
        try:
            parsed["user_obj"] = json.loads(user_raw)
        except json.JSONDecodeError:
            return None

    return parsed
