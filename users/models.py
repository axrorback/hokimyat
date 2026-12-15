from django.db import models
from django.contrib.auth.models import AbstractUser
from django.utils import timezone
import random
from datetime import timedelta


class AllowedPhoneNumber(models.Model):
    phone_number = models.CharField(max_length=15,unique=True,db_index=True)
    role = models.CharField(max_length=10,choices=[("hokim", "Hokim"),("orinbosar", "O'rinbosar"),("yordamchi", "Yordamchi"),],blank=True,null=True)
    note = models.CharField(max_length=120, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)


class CustomUser(AbstractUser):
    class Roles:
        HOKIM = 'hokim'
        ORINBOSAR = 'orinbosar'
        YORDAMCHI = 'yordamchi'
        CHOICES = (
            (HOKIM, 'hokim'),
            (ORINBOSAR, 'orinbosar'),
            (YORDAMCHI, 'yordamchi'),
        )

    first_name = models.CharField(max_length=30)
    last_name = models.CharField(max_length=30)
    phone_number = models.CharField(max_length=15)
    role = models.CharField(max_length=10, choices=Roles.CHOICES, default=Roles.YORDAMCHI)
    is_active = models.BooleanField(default=True)
    telegram_id = models.CharField(max_length=100, null=True, blank=True)


    def __str__(self):
        return f'{self.first_name} {self.last_name}'

class LoginOTP(models.Model):
    phone_number = models.CharField(max_length=15, db_index=True)
    code = models.CharField(max_length=6)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    is_used = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    @classmethod
    def issue_code(cls, phone_number: str, ttl_seconds: int = 180) -> "LoginOTP":
        cls.objects.filter(phone_number=phone_number, is_used=False).update(is_used=True)
        code = f"{random.randint(0, 999999):06d}"
        now = timezone.now()
        return cls.objects.create(
            phone_number=phone_number,
            code=code,
            expires_at=now + timedelta(seconds=ttl_seconds),
        )

    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at

    def can_verify(self) -> bool:
        return (not self.is_used) and (not self.is_expired()) and (self.attempts < self.max_attempts)
