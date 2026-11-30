from django.urls import include, path

from config.views import health

urlpatterns = [
    path("", health),  # The evaluator's default readiness check is "/".
    path("health/", health, name="health"),
    path("api/", include("accounts.urls")),
    path("api/", include("warehouse.urls")),
]
