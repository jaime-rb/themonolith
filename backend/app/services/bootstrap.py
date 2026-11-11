"""Database bootstrap: schema, reference data and initial catalogue import."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.engines.knowledge.catalog_loader import CatalogError
from app.engines.knowledge.importer import import_catalog, seed_levels, seed_local_user
from app.models import Topic

logger = logging.getLogger(__name__)


def bootstrap(db: Session, settings: Settings) -> dict[str, Any]:
    seed_levels(db)
    seed_local_user(db)
    db.commit()

    topic_count = db.scalar(select(func.count(Topic.id))) or 0
    result: dict[str, Any] = {"topic_count": topic_count, "imported": False}

    if settings.auto_seed and topic_count == 0:
        try:
            report = import_catalog(db, settings.syllabus_dir)
            result.update({"imported": True, "report": report.as_dict()})
            logger.info("Catalogue imported: %s topics", report.topics_created)
        except CatalogError as exc:
            db.rollback()
            result["catalog_error"] = str(exc)
            logger.error("Catalogue import failed: %s", exc)

    return result
