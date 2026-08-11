"""django-hq -- a developer console for Django projects.

Deliberately no imports here. ``hq.modules.status.buildinfo`` is designed to be importable from a
host project's settings module, and anything imported at package level would be dragged in with
it -- including ``django.conf.settings``, which at that moment is still being constructed.
"""
