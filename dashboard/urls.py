from django.urls import path
from .views import (
    HokimDashboardView,
    OrinbosarDashboardView,
    RoleRedirectView,
    RootEntryView,
    YordamchiDashboardView,
)

app_name = "dashboard"

urlpatterns = [
    path("", RootEntryView.as_view(), name="home"),
    path("redirect/", RoleRedirectView.as_view(), name="role_redirect"),
    path("hokim/", HokimDashboardView.as_view(), name="hokim"),
    path("orinbosar/", OrinbosarDashboardView.as_view(), name="orinbosar"),
    path("yordamchi/", YordamchiDashboardView.as_view(), name="yordamchi"),
]