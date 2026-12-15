from urllib.parse import urlencode
import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from .models import OrinbosarGroup, Task

User = get_user_model()

def is_user_in_telegram_group(tg_user_id: str, tg_chat_id: str) -> bool:
    if not tg_user_id or not tg_chat_id or not getattr(settings, "TELEGRAM_BOT_TOKEN", None):
        return False

    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/getChatMember"
    try:
        resp = requests.get(
            url,
            params={"chat_id": tg_chat_id, "user_id": int(tg_user_id)},
            timeout=8,
        )
        data = resp.json()
        if not data.get("ok"):
            return False
        status = (data.get("result") or {}).get("status")
        return status in {"creator", "administrator", "member", "restricted"}
    except Exception:
        return False


def user_can_work_on_task(user, task: Task, tg_user_id: str | None = None) -> tuple[bool, str]:
    if not user or not user.is_authenticated or not user.is_active:
        return False, "Foydalanuvchi faol emas."

    hokim_role = getattr(User.Roles, "HOKIM", "hokim")
    orinbosar_role = getattr(User.Roles, "ORINBOSAR", "orinbosar")
    yordamchi_role = getattr(User.Roles, "YORDAMCHI", "yordamchi")

    if user.role == hokim_role:
        return True, ""

    group = task.tg_group
    if not group and task.assigned_to_id:
        group = OrinbosarGroup.objects.filter(orinbosar=task.assigned_to, is_active=True).first()

    is_assigned_orinbosar = task.assigned_to_id == user.id
    is_group_member = bool(group and group.members.filter(pk=user.pk).exists())

    if user.role not in {orinbosar_role, yordamchi_role} or not (is_assigned_orinbosar or is_group_member):
        return False, "Siz ushbu topshiriq biriktirilgan guruh a’zosi emassiz."

    effective_tg_id = tg_user_id or user.telegram_id
    if group and effective_tg_id:
        if not is_user_in_telegram_group(str(effective_tg_id), str(group.tg_chat_id)):
            return False, "Siz biriktirilgan Telegram guruhida mavjud emassiz."

    return True, ""


def build_task_webapp_url(task: Task) -> str:
    """
    Telegram ichida Mini App ni ochuvchi havola qaytaradi:
    https://t.me/<bot_username>/<short_name>?startapp=task_<id>
    """
    bot_username = getattr(settings, "TELEGRAM_BOT_USERNAME", "").strip().lstrip("@")
    short_name = getattr(settings, "TELEGRAM_MINIAPP_SHORT_NAME", "").strip()

    if bot_username and short_name:
        return f"https://t.me/{bot_username}/{short_name}?startapp=task_{task.pk}"

    base_url = getattr(settings, "TASK_EVIDENCE_WEBAPP_URL", "").strip()
    if not base_url:
        raise ValueError(
            "settings.py da TELEGRAM_BOT_USERNAME / TELEGRAM_MINIAPP_SHORT_NAME yoki TASK_EVIDENCE_WEBAPP_URL sozlanmagan."
        )
    sep = "&" if "?" in base_url else "?"
    return f"{base_url}{sep}{urlencode({'task': task.pk})}"


def notify_orinbosar_group_about_task(task: Task) -> bool:
    """Task yaratilganda o'rinbosar TG guruhiga xabar va Mini App havolasini yuboradi."""
    group = task.tg_group
    if not group and task.assigned_to_id:
        group = OrinbosarGroup.objects.filter(orinbosar=task.assigned_to, is_active=True).first()
        if group:
            task.tg_group = group
            task.save(update_fields=["tg_group"])

    if not group or not getattr(settings, "TELEGRAM_BOT_TOKEN", None):
        return False

    try:
        webapp_url = build_task_webapp_url(task)
    except ValueError:
        return False

    text = (
        f"📌 <b>Yangi topshiriq biriktirildi!</b>\n"
        f"<b>Sarlavha:</b> {task.title}\n"
        f"<b>O‘rinbosar:</b> {task.assigned_to}\n"
        f"<b>Hudud:</b> {task.location_area or group.areas_note or 'Ko‘rsatilmagan'}\n"
        f"<b>Holat:</b> {task.progress}%\n\n"
        f"Guruh a’zolari joyida real-time rasmga olib biriktirishi mumkin."
    )

    payload = {
        "chat_id": group.tg_chat_id,
        "text": text,
        "parse_mode": "HTML",
        "reply_markup": {
            "inline_keyboard": [
                [
                    {
                        "text": "📸 Taskka rasm biriktirish (WebApp)",
                        "url": webapp_url,
                    }
                ]
            ]
        },
    }

    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage",
            json=payload,
            timeout=10,
        )
        return resp.ok
    except Exception:
        return False