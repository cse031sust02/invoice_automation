import io
from pathlib import Path

import pytest
from django.core.management import call_command

SAMPLES_DIR = Path(__file__).resolve().parents[4] / "samples" / "invoices"


@pytest.fixture
def screens(settings, tmp_path, accounting_api_url):
    """Replay LLM, in-process accounting API, files in a temp folder."""
    settings.MEDIA_ROOT = tmp_path
    settings.LLM_PROVIDER = "replay"
    settings.ACCOUNTING_API_URL = accounting_api_url
    return settings


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user(username="clerk", password="pw")


@pytest.fixture
def clerk(client, user, screens):
    """A logged-in browser."""
    client.force_login(user)
    return client


@pytest.fixture
def samples_read(screens):
    """The 12 samples uploaded as one batch and read."""
    call_command("process_folder", str(SAMPLES_DIR), stdout=io.StringIO())
    from apps.invoices.models import Batch

    return Batch.objects.get()
