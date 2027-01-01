"""Controlled restoration of the existing 043 analytics schema.

This helper is intentionally limited to the isolated Tracking database.  It
does not create a replacement schema and never accepts a database name from a
browser request.
"""
from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import text

EXPECTED_DATABASE = "honoua_tracking_mvp_postgres"
PRIVATE_PEPPER = "TRACKING_ANALYTICS_PEPPER"


def verify_private_collection_config(environ: dict[str, str] | None = None) -> dict[str, bool]:
    values = os.environ if environ is None else environ
    pepper = values.get(PRIVATE_PEPPER, "")
    if len(pepper) < 32 or pepper.strip() != pepper:
        raise RuntimeError("TRACKING_ANALYTICS_PEPPER absent ou invalide")
    return {"pepper_configured": True, "pepper_value_exposed": False}


def restore_analytics_043(connection, migration_path: str | Path | None = None) -> None:
    """Apply the existing migration and verify the table in the isolated DB."""
    database = connection.execute(text("SELECT current_database()")).scalar_one()
    if database != EXPECTED_DATABASE:
        raise RuntimeError("Base Tracking inattendue")
    path = Path(migration_path) if migration_path else Path(__file__).with_name("migration043.sql")
    if not path.is_file() or path.name != "migration043.sql":
        raise RuntimeError("Migration 043 absente")
    connection.exec_driver_sql(path.read_text(encoding="utf-8-sig"))
    exists = connection.execute(text("""
        SELECT to_regclass('tracking_analytics_043.events')
    """)).scalar_one()
    if exists != "tracking_analytics_043.events":
        raise RuntimeError("Table tracking_analytics_043.events absente après migration")


def analytics_state(connection) -> dict[str, bool]:
    return {
        "schema_active": connection.execute(
            text("SELECT to_regnamespace('tracking_analytics_043') IS NOT NULL")
        ).scalar_one(),
        "events_table": connection.execute(
            text("SELECT to_regclass('tracking_analytics_043.events') IS NOT NULL")
        ).scalar_one(),
        "archive_present": connection.execute(
            text("SELECT to_regnamespace('tracking_analytics_043_archive') IS NOT NULL")
        ).scalar_one(),
    }
