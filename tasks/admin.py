from django.contrib import admin
from .models import OrinbosarGroup, Task, TaskPhotoEvidence, TaskSubmissionLog

class TaskPhotoEvidenceInline(admin.TabularInline):
    model = TaskPhotoEvidence
    extra = 1
    fields = ("image", "uploaded_by", "latitude", "longitude", "captured_at", "is_live_camera", "caption")
    readonly_fields = ("captured_at",)

class TaskSubmissionLogInline(admin.TabularInline):
    model = TaskSubmissionLog
    extra = 0
    can_delete = False
    fields = ("submitted_by", "otp_verified", "otp_code_used", "document_name", "submitted_at")
    readonly_fields = fields

@admin.register(OrinbosarGroup)
class OrinbosarGroupAdmin(admin.ModelAdmin):
    list_display = ("title", "orinbosar", "tg_chat_id", "is_active")
    list_filter = ("is_active",)
    search_fields = ("title", "tg_chat_id", "areas_note", "orinbosar__first_name", "orinbosar__last_name")
    filter_horizontal = ("members",)

@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "assigned_to", "tg_group", "status", "progress", "created_by", "created_at")
    list_filter = ("status", "priority", "tg_group", "created_at")
    search_fields = ("title", "description", "location_area")
    autocomplete_fields = ("created_by", "assigned_to", "tg_group", "submitted_by")
    inlines = [TaskPhotoEvidenceInline, TaskSubmissionLogInline]

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.recalculate_partial_progress(partial_target=40)


@admin.register(TaskPhotoEvidence)
class TaskPhotoEvidenceAdmin(admin.ModelAdmin):
    list_display = ("id", "task", "uploaded_by", "latitude", "longitude", "captured_at", "is_live_camera")
    list_filter = ("is_live_camera", "captured_at")
    search_fields = ("task__title", "caption", "uploaded_by__username")

@admin.register(TaskSubmissionLog)
class TaskSubmissionLogAdmin(admin.ModelAdmin):
    list_display = ("id", "task", "submitted_by", "otp_verified", "otp_code_used", "submitted_at")
    list_filter = ("otp_verified", "submitted_at")
    search_fields = ("task__title", "document_name", "submitted_by__username")