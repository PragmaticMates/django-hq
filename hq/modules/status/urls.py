"""Status module URLs, mounted by the console under the module's slug."""

from __future__ import annotations

from django.urls import path

from hq.modules.status import views

urlpatterns = [
    path("", views.StatusView.as_view(), name="index"),
    path("json/", views.StatusJSONView.as_view(), name="json"),
]
