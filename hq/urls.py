"""Console URLs.

Two of them. Modules are panels on the one page, not pages of their own, so nothing here is
per-module and the console can be mounted anywhere without a module knowing where.
"""

from __future__ import annotations

from django.urls import path

from hq import views

app_name = "hq"

urlpatterns = [
    path("", views.ConsoleView.as_view(), name="index"),
    path("json/", views.ConsoleJSONView.as_view(), name="json"),
]
