from django.urls import path

from . import operator_views


app_name = "operator"

urlpatterns = [
    path("setup/", operator_views.setup_view, name="setup"),
    path("schedule/", operator_views.schedule_view, name="schedule"),
    path("students/", operator_views.students_view, name="students"),
]
