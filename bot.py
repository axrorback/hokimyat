import asyncio
import logging
import os
import sys
import django

# 1. Django muhitini yuklash
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")  # o'zingizning settings yo'lingizni yozing
django.setup()

from asgiref.sync import sync_to_async
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    WebAppInfo,
)
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils.crypto import get_random_string

from users.models import AllowedPhoneNumber
from users.service import normalize_uz_phone

User = get_user_model()

BOT_TOKEN = settings.TELEGRAM_BOT_TOKEN
WEBAPP_URL = "https://hokimyat-demo.agropulse.uz/auth/tg-login/"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()



@sync_to_async
def get_user_by_tg_id(tg_id: str):
    return User.objects.filter(telegram_id=tg_id, is_active=True).first()


@sync_to_async
def check_allowed_and_link_user(tg_id: str, raw_phone: str, first_name: str, last_name: str):
    phone = normalize_uz_phone(raw_phone)
    allowed = AllowedPhoneNumber.objects.filter(phone_number=phone, is_active=True).first()
    if not allowed:
        return None, "Ushbu telefon raqamiga tizimdan foydalanish ruxsati berilmagan."

    target_role = allowed.role or getattr(User.Roles, "YORDAMCHI", "yordamchi")
    user = User.objects.filter(phone_number=phone).first()

    if not user:
        base_username = f"u_{phone.lstrip('+')}"
        username = base_username
        while User.objects.filter(username=username).exists():
            username = f"{base_username}_{get_random_string(4)}"

        user = User.objects.create_user(
            username=username,
            phone_number=phone,
            first_name=first_name or "Foydalanuvchi",
            last_name=last_name or "",
            role=target_role,
            telegram_id=tg_id,
            is_active=True,
        )
    else:
        if not user.is_active:
            return None, "Sizning hisobingiz faolsizlantirilgan."
        user.telegram_id = tg_id
        if allowed.role:
            user.role = allowed.role
        user.save(update_fields=["telegram_id", "role"])

    return user, None


# --- Klaviaturalar ---

def get_webapp_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🚀 Tizimga kirish (WebApp)",
                    web_app=WebAppInfo(url=WEBAPP_URL),
                )
            ]
        ]
    )


def get_contact_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📞 Telefon raqamni ulashish", request_contact=True)]
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


# --- Handlerlar ---

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    tg_id = str(message.from_user.id)
    user = await get_user_by_tg_id(tg_id)

    if user:
        await message.answer(
            f"Assalomu alaykum, <b>{user.first_name}</b>!\n"
            f"Sizning rolingiz: <code>{user.role}</code>\n\n"
            f"Tizimga kirish uchun quyidagi tugmani bosing:",
            reply_markup=get_webapp_keyboard(),
            parse_mode="HTML",
        )
    else:
        await message.answer(
            "Assalomu alaykum! Tizimga kirish uchun avval ruxsat etilgan telefon raqamingizni tasdiqlang.\n\n"
            "Pastdagi <b>«📞 Telefon raqamni ulashish»</b> tugmasini bosing:",
            reply_markup=get_contact_keyboard(),
            parse_mode="HTML",
        )


@dp.message(F.contact)
async def handle_contact(message: types.Message):
    contact = message.contact
    # Boshqa birovning kontaktini forward qilishining oldini olish
    if contact.user_id != message.from_user.id:
        await message.answer("Iltimos, faqat o‘zingizning telefon raqamingizni yuboring.")
        return

    tg_id = str(message.from_user.id)
    user, error = await check_allowed_and_link_user(
        tg_id=tg_id,
        raw_phone=contact.phone_number,
        first_name=message.from_user.first_name,
        last_name=message.from_user.last_name,
    )

    if error:
        await message.answer(f"❌ {error}", reply_markup=ReplyKeyboardRemove())
        return

    await message.answer(
        f"✅ Raqamingiz tasdiqlandi! (Rol: <code>{user.role}</code>)",
        reply_markup=ReplyKeyboardRemove(),
        parse_mode="HTML",
    )
    await message.answer(
        "Endi tizimga avtomatik kirishingiz mumkin:",
        reply_markup=get_webapp_keyboard(),
    )


async def main():
    logging.basicConfig(level=logging.INFO)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())