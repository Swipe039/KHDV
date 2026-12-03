from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", include("parking.operator_urls")),
    path("", include("parking.urls")),
    path("admin/", admin.site.urls),
]
