"""What the database still owes the code running against it."""

from __future__ import annotations

import logging

from django.db import DatabaseError, connection
from django.db.migrations.executor import MigrationExecutor

from hq.caching import per_request

logger = logging.getLogger(__name__)


@per_request
def pending_migrations(request=None):
    """The whole plan, not a count -- a bare number says something is wrong without saying what.

    ``None`` means the question could not be asked at all, which is a different answer from an
    empty list, and the panel says so rather than claiming everything is applied.
    """
    try:
        executor = MigrationExecutor(connection)
        plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
    except DatabaseError:
        logger.warning("HQ could not read the migration plan", exc_info=True)
        return None

    return [{"app": migration.app_label, "name": migration.name} for migration, _backwards in plan]
