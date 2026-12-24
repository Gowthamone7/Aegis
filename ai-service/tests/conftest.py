"""
Pytest configuration — enforces strict isolation onto aegis_test_db.

Runs at module import time BEFORE any test module imports eka.api / eka.db
(which trigger init_db() on import).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine.url import URL, make_url

_AI_SERVICE_DIR = Path(__file__).resolve().parent.parent
if str(_AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(_AI_SERVICE_DIR))

PROTECTED_DATABASES = {"aegis_db", "aegis_prod", "aegis_production"}
REQUIRED_PG_TEST_DB = "aegis_test_db"


def _abort(msg: str) -> None:
    pytest.exit(f"\n[CRITICAL TEST ISOLATION ABORT] {msg}\n", returncode=3)


def _assert_safe_test_url(raw_url: str) -> URL:
    try:
        parsed = make_url(raw_url)
    except Exception as exc:
        _abort(f"Malformed database URL (cannot parse): {type(exc).__name__}")

    backend = (parsed.get_backend_name() or "").lower()
    db_name = (parsed.database or "").strip()
    db_lower = db_name.lower()

    if backend != "sqlite" and not db_name:
        _abort(f"Refusing to run tests with empty database name ({parsed.render_as_string(hide_password=True)}).")

    if db_lower in PROTECTED_DATABASES:
        _abort(
            f"Refusing to run tests against protected database '{db_name}' "
            f"({parsed.render_as_string(hide_password=True)})."
        )

    if backend.startswith("postgres") and db_name != REQUIRED_PG_TEST_DB:
        _abort(
            f"PostgreSQL tests must target '{REQUIRED_PG_TEST_DB}', got '{db_name}' "
            f"({parsed.render_as_string(hide_password=True)})."
        )

    return parsed


def _resolve_test_url() -> URL:
    explicit = os.environ.get("TEST_DATABASE_URL", "").strip()
    if explicit:
        return _assert_safe_test_url(explicit)

    # Derive aegis_test_db URL from DATABASE_URL env or .env settings
    raw_base = os.environ.get("DATABASE_URL", "").strip()
    if not raw_base:
        from eka.config import settings as _base_settings

        raw_base = _base_settings.database_url

    try:
        base_url = make_url(raw_base)
    except Exception as exc:
        _abort(f"Cannot parse base DATABASE_URL to derive test URL: {type(exc).__name__}")

    if not (base_url.get_backend_name() or "").lower().startswith("postgres"):
        _abort(
            f"Expected PostgreSQL base DATABASE_URL to derive '{REQUIRED_PG_TEST_DB}', "
            f"got '{base_url.get_backend_name()}'."
        )

    derived = base_url.set(database=REQUIRED_PG_TEST_DB)
    return _assert_safe_test_url(derived.render_as_string(hide_password=False))


def _bootstrap_test_db() -> None:
    test_url = _resolve_test_url()
    test_url_str = test_url.render_as_string(hide_password=False)

    # Override env vars so Pydantic Settings and any subprocesses stay isolated & offline
    os.environ["DATABASE_URL"] = test_url_str
    os.environ["LLM_PROVIDER"] = "offline"
    os.environ["EMBEDDINGS"] = "hashing"
    os.environ["SEED_DEMO_USERS"] = "true"
    os.environ["JWT_SECRET"] = "test-only-jwt-secret-key-at-least-32-bytes-long!"

    from eka.config import settings
    from eka.db import get_engine, reset_engine
    from eka.embeddings import reset_embedder
    from eka.providers import _provider_cache
    from eka.store import reset_store

    settings.llm_provider = "offline"
    settings.embeddings = "hashing"
    settings.seed_demo_users = True
    settings.jwt_secret = "test-only-jwt-secret-key-at-least-32-bytes-long!"
    _provider_cache.clear()
    reset_embedder()
    reset_store()

    # Re-bind module-level _engine and _SessionLocal (disposing any prior pool)
    reset_engine(test_url_str)

    # Re-validate both settings.database_url and active engine URL
    _assert_safe_test_url(settings.database_url)
    _assert_safe_test_url(get_engine().url.render_as_string(hide_password=False))

    # Run Alembic migrations against aegis_test_db BEFORE test modules run init_db()
    alembic_ini = _AI_SERVICE_DIR / "alembic.ini"
    alembic_cfg = Config(str(alembic_ini))
    command.upgrade(alembic_cfg, "head")


# Execute immediately on conftest import (before test module collection/imports)
_bootstrap_test_db()


@pytest.fixture(scope="session", autouse=True)
def verify_isolated_test_database():
    """Fail-closed session guard ensuring tests remain bound to aegis_test_db."""
    from eka.config import settings
    from eka.db import get_engine, init_db

    _assert_safe_test_url(settings.database_url)
    _assert_safe_test_url(get_engine().url.render_as_string(hide_password=False))
    init_db()
