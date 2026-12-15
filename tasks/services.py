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


def notify_orinbosar_group_about_task(task: Task) -> bool:
    """Task yaratilganda o'rinbosar TG guruhiga xabar va WebApp havolasini yuboradi."""
    group = task.tg_group
    if not group or not getattr(settings, "TELEGRAM_BOT_TOKEN", None):
        return False

    base_webapp_url = getattr(settings, "TASK_EVIDENCE_WEBAPP_URL", "")
    if not base_webapp_url:
        return False

    sep = "&" if "?" in base_webapp_url else "?"
    webapp_url = f"{base_webapp_url}{sep}{urlencode({'task': task.pk})}"

    text = (
        f"📌 <b>Yangi topshiriq biriktirildi!</b>\n"
        f"<b>Sarlavha:</b> {task.title}\n"
        f"<b>O‘rinbosar:</b> {task.assigned_to}\n"
        f"<b>Hudud:</b> {task.location_area or task.tg_group.areas_note or 'Ko‘rsatilmagan'}\n"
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
                        "web_app": {"url": webapp_url},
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