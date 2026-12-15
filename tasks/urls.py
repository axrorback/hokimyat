from django.urls import path
from .views import (
    RequestTaskSubmitOTPView,
    TaskCreateView,
    TaskDetailView,
    TaskEvidenceWebAppView,
    TaskListView,
    TaskOfficeSubmitView,
    TaskPhotoUploadApiView,
)

app_name = "tasks"

urlpatterns = [
    path("", TaskListView.as_view(), name="list"),
    path("create/", TaskCreateView.as_view(), name="create"),
    path("<int:pk>/", TaskDetailView.as_view(), name="detail"),
    path("<int:pk>/submit-office/", TaskOfficeSubmitView.as_view(), name="submit_office"),
    path("<int:pk>/request-submit-otp/", RequestTaskSubmitOTPView.as_view(), name="request_submit_otp"),
    path("webapp/camera/", TaskEvidenceWebAppView.as_view(), name="webapp_camera"),
    path("api/photos/upload/", TaskPhotoUploadApiView.as_view(), name="api_upload_photos"),
]