"""Tests for Alembic migrations and schema completeness."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.db.session import build_engine

EXPECTED_TABLES = {
    "users",
    "refresh_tokens",
    "entrepreneur_profiles",
    "schemes",
    "eligibility_criteria",
    "documents_required",
    "source_documents",
    "scheme_chunks",
    "scheme_versions",
    "recommendations",
    "feedback",
    "saved_schemes",
    "audit_log",
    "evaluation_runs",
    "notifications",
}


def test_alembic_upgrade_and_downgrade(tmp_path: Path) -> None:
    """Verify initial migration creates all required tables and cleanly downgrades."""
    backend_dir = Path(__file__).resolve().parents[1]
    db_path = tmp_path / "migration_test.db"
    db_url = f"sqlite:///{db_path}"

    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "head")
    engine = build_engine(db_url)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert EXPECTED_TABLES.issubset(tables)
    engine.dispose()

    command.downgrade(alembic_cfg, "base")
    engine = build_engine(db_url)
    inspector = inspect(engine)
    tables_after_downgrade = set(inspector.get_table_names())
    assert not (EXPECTED_TABLES & tables_after_downgrade)
    engine.dispose()
