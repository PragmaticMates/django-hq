"""Console URLs.

Mounted wherever the project likes -- ``path("hq/", include("hq.urls"))`` is the obvious choice,
but nothing here assumes it. Each module is nested under its own slug and namespace, so a module
reverses its own views as ``hq:<slug>:<name>`` and never has to know where the console sits.
"""

from __future__ import annotations

from django.urls import include, path

from hq import views
from hq.registry import modules

app_name = "hq"

urlpatterns = [
    path("", views.OverviewView.as_view(), name="index"),
]

for module in modules():
    urlpatterns.append(
        path(f"{module.slug}/", include((module.get_urls(), module.slug), namespace=module.slug)),
    )
