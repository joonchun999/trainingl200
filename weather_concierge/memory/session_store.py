"""Persistent ADK session and long-term memory service factories."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from google.adk.memory import InMemoryMemoryService
from google.adk.memory import SqliteMemoryService
from google.adk.sessions import DatabaseSessionService
from google.adk.sessions import InMemorySessionService

from weather_concierge.config import AppSettings

logger = logging.getLogger(__name__)


def _ensure_sqlite_parent_dir(db_url: str) -> None:
    """Create parent directories for file-backed SQLite URLs before opening connections."""
    for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
        if db_url.startswith(prefix):
            raw_path = db_url[len(prefix) :]
            if raw_path and raw_path != ":memory:":
                Path(raw_path).expanduser().resolve().parent.mkdir(
                    parents=True, exist_ok=True
                )
            return


def create_session_service(
    settings: AppSettings,
    *,
    ephemeral: bool = False,
) -> Any:
    """Create an ADK session service backed by a persistent SQL database.

    Uses ``DatabaseSessionService`` (SQLite locally or PostgreSQL/Cloud SQL in prod)
    so conversational history and ``user:`` / ``app:`` state survive restarts.
    """
    if ephemeral:
        logger.info("Initializing InMemorySessionService for ephemeral execution")
        return InMemorySessionService()

    _ensure_sqlite_parent_dir(settings.session_db_url)
    logger.info(
        "Initializing persistent DatabaseSessionService",
        extra={"structured_fields": {"db_backend": settings.session_db_url.split("://", 1)[0]}},
    )
    return DatabaseSessionService(db_url=settings.session_db_url)


def create_memory_service(
    settings: AppSettings,
    *,
    ephemeral: bool = False,
) -> Any:
    """Create an ADK MemoryService for cross-session long-term recall.

    Selects Vertex AI Memory Bank when ``VERTEX_AGENT_ENGINE_ID`` is set,
    otherwise uses persistent ``SqliteMemoryService`` (or ``InMemoryMemoryService``
    for ephemeral tests).
    """
    if ephemeral:
        return InMemoryMemoryService()

    agent_engine_id = os.environ.get("VERTEX_AGENT_ENGINE_ID", "").strip()
    location = os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1").strip()
    if settings.gcp_project_id and agent_engine_id:
        from google.adk.memory import VertexAiMemoryBankService

        logger.info("Initializing VertexAiMemoryBankService")
        return VertexAiMemoryBankService(
            project=settings.gcp_project_id,
            location=location,
            agent_engine_id=agent_engine_id,
        )

    memory_db = Path(os.environ.get("MEMORY_DB_PATH", "./data/weather_memory.db"))
    memory_db.parent.mkdir(parents=True, exist_ok=True)
    logger.info(
        "Initializing persistent SqliteMemoryService",
        extra={"structured_fields": {"memory_db_path": str(memory_db)}},
    )
    return SqliteMemoryService(db_path=memory_db)
