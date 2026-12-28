"""Idempotent, non-destructive schema migration helpers for existing databases."""
import logging
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

_SAFE_COLUMN_MIGRATIONS = [
    ("complaints", "latitude", "FLOAT"),
    ("complaints", "longitude", "FLOAT"),
    ("complaints", "cluster_id", "VARCHAR(36)"),
    ("complaint_attachments", "attachment_type", "VARCHAR(30) DEFAULT 'evidence' NOT NULL"),
    ("notification_preferences", "whatsapp_enabled", "BOOLEAN DEFAULT FALSE NOT NULL"),
    ("notification_preferences", "whatsapp_opt_in_at", "TIMESTAMP WITH TIME ZONE"),
]


def ensure_schema_columns(engine: Engine) -> None:
    """Safely adds new nullable/defaulted columns if they do not exist yet."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    dialect = engine.dialect.name

    with engine.begin() as conn:
        for table_name, col_name, col_def in _SAFE_COLUMN_MIGRATIONS:
            if table_name not in existing_tables:
                continue
            cols = {c["name"] for c in inspector.get_columns(table_name)}
            if col_name in cols:
                continue
            try:
                if dialect == "postgresql":
                    conn.execute(text(f'ALTER TABLE "{table_name}" ADD COLUMN IF NOT EXISTS "{col_name}" {col_def}'))
                else:
                    conn.execute(text(f'ALTER TABLE "{table_name}" ADD COLUMN "{col_name}" {col_def}'))
                logger.info("Added column %s.%s", table_name, col_name)
            except Exception as exc:
                logger.warning("Skipping column migration %s.%s: %s", table_name, col_name, exc)
