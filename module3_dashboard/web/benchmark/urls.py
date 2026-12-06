from django.urls import path

from . import views

app_name = "benchmark"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("matrix/", views.matrix, name="matrix"),
    path("inspector/", views.inspector, name="inspector"),
    path("playground/", views.playground, name="playground"),
    path("playground/case/<int:case_id>/image/", views.playground_image, name="playground_image"),
    path("verify/", views.verify, name="verify"),
    path("image/<int:task_id>/", views.task_image, name="task_image"),
]
