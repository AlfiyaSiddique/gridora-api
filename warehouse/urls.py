from django.urls import path

from warehouse import views

urlpatterns = [
    path("warehouse/", views.warehouse_snapshot, name="warehouse"),
    path("pallets/", views.load, name="pallet-load"),
    path("pallets/<int:pk>/", views.pallet_detail, name="pallet-detail"),
    path("pallets/<int:pk>/unload/", views.unload, name="pallet-unload"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("movements/", views.movements, name="movements"),
    path("shuttle/", views.shuttle, name="shuttle"),
]
