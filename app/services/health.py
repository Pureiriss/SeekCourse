from __future__ import annotations

import logging

from ..api.schemas import Health
from ..core.db import get_database
from ..core.migrations import current_version, expected_version

logger = logging.getLogger("seekcourse.health")


def liveness() -> Health:
    return Health(status="ok")


def readiness() -> Health:
    try:
        database = get_database()
        database.ping()
        applied = current_version(database, database.database)
        if applied != expected_version():
            logger.warning(
                "migration mismatch applied=%s expected=%s",
                applied,
                expected_version(),
            )
            return Health(status="unavailable")
        return Health(status="ok")
    except Exception:
        logger.exception("readiness probe failed")
        return Health(status="unavailable")
