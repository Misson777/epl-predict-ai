from django.contrib import admin
from django.urls import path
from apps.core.views import health
from apps.data_ingestion.views import competition

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health),
    path("api/provider/competition/", competition),
]
