"""Runtime configuration.

Rule from the ticket: configuration and secrets are read from environment
variables only -- nothing is persisted into the repository, and no secret has
a baked-in default.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from app.constants import (
    DEFAULT_APPROVAL_VALID_DAYS,
    DEFAULT_ESCALATE_AFTER_HOURS,
    DEFAULT_REMIND_AFTER_HOURS,
)


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


@dataclass(frozen=True)
class Settings:
    """Immutable snapshot of the process environment."""

    database_url: str
    app_env: str = "dev"
    approval_valid_days: int = DEFAULT_APPROVAL_VALID_DAYS
    remind_after_hours: int = DEFAULT_REMIND_AFTER_HOURS
    escalate_after_hours: int = DEFAULT_ESCALATE_AFTER_HOURS
    notify_base_url: str | None = None
    app_schema: str | None = None

    #: PostgreSQL schema pinned in the connection search_path. Empty in a
    #: single-project database; set when several projects share one instance.

    @classmethod
    def load(cls) -> "Settings":
        database_url = os.environ.get("DATABASE_URL", "").strip()
        if not database_url:
            raise RuntimeError(
                "DATABASE_URL is not set. Export it before starting the service "
                "(see README section Configuration)."
            )
        base = os.environ.get("NOTIFY_BASE_URL", "").strip()
        schema = os.environ.get("APP_SCHEMA", "").strip()
        return cls(
            database_url=database_url,
            app_env=os.environ.get("APP_ENV", "dev"),
            approval_valid_days=_int_env(
                "APPROVAL_VALID_DAYS", DEFAULT_APPROVAL_VALID_DAYS
            ),
            remind_after_hours=_int_env(
                "REMIND_AFTER_HOURS", DEFAULT_REMIND_AFTER_HOURS
            ),
            escalate_after_hours=_int_env(
                "ESCALATE_AFTER_HOURS", DEFAULT_ESCALATE_AFTER_HOURS
            ),
            notify_base_url=base or None,
            app_schema=schema or None,
        )
