from django.urls import path

from . import student_views


app_name = "student"

urlpatterns = [
    path("", student_views.overview_view, name="overview"),
    path("dang-nhap/", student_views.login_view, name="login"),
    path("logout/", student_views.logout_view, name="logout"),
    path("timetable/", student_views.timetable_view, name="timetable"),
    path("register/", student_views.registrations_view, name="registrations"),
    path("result/", student_views.result_view, name="result"),
    path("dang-xuat/", student_views.logout_view, name="legacy_logout"),
    path("thoi-khoa-bieu/", student_views.timetable_view, name="legacy_timetable"),
    path("dang-ky/", student_views.registrations_view, name="legacy_registrations"),
]
