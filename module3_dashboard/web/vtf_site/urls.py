from django.urls import include, path
from django.views.generic.base import RedirectView

from django.conf import settings

urlpatterns = [
    path("favicon.ico", RedirectView.as_view(
        url=f"{settings.STATIC_URL.rstrip('/')}/benchmark/favicon.svg", permanent=True
    )),
    path("", include("benchmark.urls")),
]
