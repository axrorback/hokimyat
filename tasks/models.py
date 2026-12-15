from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

User = get_user_model()


class OrinbosarGroup(models.Model):
    orinbosar = models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="orinbosar_group",verbose_name="O‘rinbosar",)
    tg_chat_id = models.CharField(max_length=64, unique=True, verbose_name="Telegram guruh ID")
    title = models.CharField(max_length=150, verbose_name="Guruh / yo‘nalish nomi")
    areas_note = models.TextField(blank=True, verbose_name="Biriktirilgan mahalla va ko‘chalar")
    members = models.ManyToManyField(settings.AUTH_USER_MODEL,blank=True,related_name="member_orinbosar_groups",verbose_name="Guruh a’zolari (yordamchilar)",)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.title} ({self.tg_chat_id})"

    def clean(self):
        super().clean()
        orinbosar_role = getattr(User.Roles, "ORINBOSAR", "orinbosar")
        if self.orinbosar_id and self.orinbosar.role != orinbosar_role:
            raise ValidationError({"orinbosar": "Guruh egasi faqat ORINBOSAR rolida bo‘lishi kerak."})


class Task(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "Yangi"
        IN_PROGRESS = "in_progress", "Jarayonda (qisman)"
        READY_FOR_REVIEW = "ready_for_review", "Hokimga yuborilgan (tekshiruvda)"
        APPROVED = "approved", "Tasdiqlangan"
        RETURNED = "returned", "Qaytarilgan"

    class Priority(models.TextChoices):
        LOW = "low", "Past"
        MEDIUM = "medium", "O‘rta"
        HIGH = "high", "Yuqori"
        URGENT = "urgent", "Shoshilinch"

    title = models.CharField(max_length=255, verbose_name="Topshiriq sarlavhasi")
    description = models.TextField(blank=True, verbose_name="Batafsil tavsif")
    location_area = models.CharField(max_length=255, blank=True, verbose_name="Mahalla / ko‘cha")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="created_tasks",verbose_name="Yaratuvchi (Hokim)",)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="assigned_tasks",verbose_name="Biriktirilgan o‘rinbosar",)
    tg_group = models.ForeignKey(OrinbosarGroup,on_delete=models.SET_NULL,null=True,blank=True,related_name="tasks",verbose_name="Telegram guruh",)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.NEW)
    priority = models.CharField(max_length=16, choices=Priority.choices, default=Priority.MEDIUM)
    progress = models.PositiveSmallIntegerField(default=0,validators=[MinValueValidator(0), MaxValueValidator(100)],verbose_name="Bajarilish foizi (%)",)
    deadline = models.DateTimeField(null=True, blank=True, verbose_name="Muddati")
    office_document = models.FileField(upload_to="tasks/documents/%Y/%m/",null=True,blank=True,validators=[FileExtensionValidator(allowed_extensions=["pdf", "docx"])],verbose_name="Hisobot hujjati (PDF / DOCX)",)
    office_summary = models.TextField(blank=True, verbose_name="Batafsil tushuntirish")
    submitted_for_review_at = models.DateTimeField(null=True, blank=True)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.SET_NULL,null=True,blank=True,related_name="submitted_tasks",verbose_name="Tekshiruvga yuborgan xodim",)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.progress}%)"

    def clean(self):
        super().clean()
        hokim_role = getattr(User.Roles, "HOKIM", "hokim")
        orinbosar_role = getattr(User.Roles, "ORINBOSAR", "orinbosar")

        if self.created_by_id and self.created_by.role != hokim_role:
            raise ValidationError({"created_by": "Faqat HOKIM topshiriq yarata oladi."})

        if self.assigned_to_id:
            if not self.assigned_to.is_active or self.assigned_to.role != orinbosar_role:
                raise ValidationError({"assigned_to": "Topshiriq faqat faol ORINBOSARga biriktiriladi."})

    def save(self, *args, **kwargs):
        if self.assigned_to_id and not self.tg_group_id:
            grp = OrinbosarGroup.objects.filter(orinbosar=self.assigned_to, is_active=True).first()
            if grp:
                self.tg_group = grp
        self.full_clean()
        return super().save(*args, **kwargs)

    def recalculate_partial_progress(self, partial_target: int = 40):
        if self.status in {self.Status.READY_FOR_REVIEW, self.Status.APPROVED}:
            return
        has_photos = self.photos.exists()
        if has_photos and self.progress < partial_target:
            self.progress = partial_target
            self.status = self.Status.IN_PROGRESS
            self.save(update_fields=["progress", "status", "updated_at"])


class TaskPhotoEvidence(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="photos")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="uploaded_task_photos",)
    image = models.ImageField(upload_to="tasks/evidence/%Y/%m/%d/")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    accuracy_meters = models.FloatField(null=True, blank=True)
    captured_at = models.DateTimeField(default=timezone.now, verbose_name="Rasm olingan vaqt")
    is_live_camera = models.BooleanField(default=True, verbose_name="Real-time kamera")
    caption = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-captured_at"]


class TaskSubmissionLog(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="submission_logs")
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    otp_verified = models.BooleanField(default=False)
    otp_code_used = models.CharField(max_length=6)
    office_summary_snapshot = models.TextField()
    document_name = models.CharField(max_length=255)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-submitted_at"]