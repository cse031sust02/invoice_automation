"""SPEC-002: project, settings and worker."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.management import call_command
from django.db import connection
from django.urls import reverse

SRC_DIR = Path(__file__).resolve().parents[3]


def load_settings(**env_overrides) -> subprocess.CompletedProcess:
    """Import config.settings in a fresh interpreter with the given environment."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "ACCOUNTING_"))}
    env.update(env_overrides)
    code = (
        "from config import settings as s; "
        "print(s.ACCOUNTING_API_URL); print(s.DATA_DIR); print(s.MEDIA_ROOT)"
    )
    return subprocess.run(
        [sys.executable, "-c", code], cwd=SRC_DIR, env=env, capture_output=True, text=True
    )


@pytest.mark.django_db
def test_health_endpoint_reports_ok(client, settings, accounting_api_url):
    settings.ACCOUNTING_API_URL = accounting_api_url
    response = client.get(reverse("api-health"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "accounting_api": "ok"}


@pytest.mark.django_db
def test_health_endpoint_reports_accounting_api_down(client):
    # The autouse fixture points ACCOUNTING_API_URL at a port with nothing listening.
    response = client.get(reverse("api-health"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "accounting_api": "down"}


@pytest.mark.django_db
def test_home_page_renders(client):
    response = client.get(reverse("home"))
    assert response.status_code == 200
    assert "invoices/home.html" in [t.name for t in response.templates]


def test_settings_read_from_environment(tmp_path):
    result = load_settings(ACCOUNTING_API_URL="http://accounting-api:8080", DATA_DIR=str(tmp_path))
    assert result.returncode == 0, result.stderr
    api_url, data_dir, media_root = result.stdout.splitlines()
    assert api_url == "http://accounting-api:8080"
    assert Path(data_dir) == tmp_path.resolve()
    assert Path(media_root) == tmp_path.resolve() / "media"


def test_production_refuses_default_secret_key(tmp_path):
    result = load_settings(DJANGO_DEBUG="0", DATA_DIR=str(tmp_path))
    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY must be set" in result.stderr


def test_empty_values_fall_back_to_defaults(tmp_path):
    result = load_settings(DJANGO_SECRET_KEY="", ACCOUNTING_API_URL="", DATA_DIR=str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[0] == "http://localhost:8080"


def test_production_accepts_real_secret_key(tmp_path):
    result = load_settings(DJANGO_DEBUG="0", DJANGO_SECRET_KEY="x" * 50, DATA_DIR=str(tmp_path))
    assert result.returncode == 0, result.stderr


@pytest.mark.django_db(transaction=True)
def test_sqlite_uses_wal_mode(settings, tmp_path):
    # The test database is in memory, where WAL does not apply; check a file database.
    from django.db.backends.sqlite3.base import DatabaseWrapper

    db_settings = {**connection.settings_dict, "NAME": str(tmp_path / "wal.sqlite3")}
    wrapper = DatabaseWrapper(db_settings)
    try:
        with wrapper.cursor() as cursor:
            cursor.execute("PRAGMA journal_mode")
            assert cursor.fetchone()[0] == "wal"
    finally:
        wrapper.close()


@pytest.mark.django_db
def test_run_worker_once_exits_cleanly():
    call_command("run_worker", "--once")
