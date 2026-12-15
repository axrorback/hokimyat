from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import CustomUser , AllowedPhoneNumber


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "first_name", "last_name", "phone_number", "role", "is_active")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("username", "first_name", "last_name", "phone_number", "telegram_id")
    fieldsets = UserAdmin.fieldsets + (
        ("Qo‘shimcha ma’lumotlar", {"fields": ("phone_number", "role", "telegram_id")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Qo‘shimcha ma’lumotlar", {"fields": ("phone_number", "role", "telegram_id")}),
    )

@admin.register(AllowedPhoneNumber)
class AllowedPhoneNumberAdmin(admin.ModelAdmin):
    list_display = ("phone_number",)