from django.urls import include, path
from django.views.generic import RedirectView

from . import portal_views, student_views


urlpatterns = [
    path("", portal_views.home_view, name="sample_data"),
    path("login/", student_views.login_view, name="login"),
    path("logout/", student_views.logout_view, name="logout"),
    path("student/", include("parking.student_urls")),
    path("sinh-vien/", RedirectView.as_view(pattern_name="student:overview")),
    path("sinh-vien/dang-nhap/", RedirectView.as_view(pattern_name="login")),
    path("sinh-vien/thoi-khoa-bieu/", RedirectView.as_view(pattern_name="student:timetable")),
    path("sinh-vien/dang-ky/", RedirectView.as_view(pattern_name="student:registrations")),
    path("xep-lich/", RedirectView.as_view(pattern_name="operator:schedule"), name="schedule"),
    path("students/", RedirectView.as_view(pattern_name="operator:students"), name="student_list"),
]
