"""The login page fills in the demo account for local runs, and only then."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db

LOGIN = reverse("login")


@pytest.fixture
def demo_account(monkeypatch, settings):
    monkeypatch.setenv("APP_USERNAME", "clerk-001")
    monkeypatch.setenv("APP_PASSWORD", "demo@123")
    settings.DEBUG = True
    settings.LOGIN_PREFILL = True


def test_prefilled_in_debug(client, demo_account):
    html = client.get(LOGIN).content.decode()
    assert 'value="clerk-001"' in html
    assert 'value="demo@123"' in html
    assert "Demo account filled in" in html


def test_prefilled_login_works(client, demo_account, django_user_model):
    django_user_model.objects.create_user("clerk-001", password="demo@123")
    response = client.post(LOGIN, {"username": "clerk-001", "password": "demo@123"})
    assert response.status_code == 302 and response["Location"] == "/"


def test_never_prefilled_without_debug(client, demo_account, settings):
    settings.DEBUG = False
    html = client.get(LOGIN).content.decode()
    assert "demo@123" not in html and "clerk-001" not in html


def test_can_be_turned_off(client, demo_account, settings):
    settings.LOGIN_PREFILL = False
    assert "demo@123" not in client.get(LOGIN).content.decode()


def test_not_prefilled_without_an_account(client, demo_account, monkeypatch):
    monkeypatch.delenv("APP_PASSWORD")
    html = client.get(LOGIN).content.decode()
    assert "Demo account filled in" not in html


def test_wrong_password_keeps_the_typed_username(client, demo_account):
    response = client.post(LOGIN, {"username": "someone", "password": "nope"})
    html = response.content.decode()
    assert "Wrong username or password." in html
    assert 'value="someone"' in html
