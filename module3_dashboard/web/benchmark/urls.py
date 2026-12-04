from django.urls import path

from . import views

app_name = "benchmark"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("matrix/", views.matrix, name="matrix"),
    path("inspector/", views.inspector, name="inspector"),
    path("verify/", views.verify, name="verify"),
    path("image/<int:task_id>/", views.task_image, name="task_image"),
]
