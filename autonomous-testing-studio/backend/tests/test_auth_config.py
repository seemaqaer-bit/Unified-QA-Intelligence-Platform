
import pytest

from backend.auth.config import load_auth_settings


def configure_environment(monkeypatch, environment):
    monkeypatch.setenv("ATS_ENVIRONMENT", environment)

    for name in (
        "ATS_ALLOW_DEVELOPMENT_INVITATION_LINKS",
        "ATS_FRONTEND_BASE_URL",
        "ATS_LOGIN_RATE_LIMIT_SECRET",
        "ATS_COOKIE_SECURE",
    ):
        monkeypatch.delenv(name, raising=False)

    if environment == "production":
        monkeypatch.setenv(
            "ATS_LOGIN_RATE_LIMIT_SECRET",
            "0123456789abcdef0123456789abcdef",
        )


def test_development_invitation_links_enabled_by_default(monkeypatch):
    configure_environment(monkeypatch, "development")

    settings = load_auth_settings()

    assert settings.allow_development_invitation_links is True
    assert settings.frontend_base_url == "http://127.0.0.1:5173"


def test_test_environment_invitation_links_disabled_by_default(monkeypatch):
    configure_environment(monkeypatch, "test")

    settings = load_auth_settings()

    assert settings.allow_development_invitation_links is False


def test_production_invitation_links_disabled_by_default(monkeypatch):
    configure_environment(monkeypatch, "production")

    settings = load_auth_settings()

    assert settings.allow_development_invitation_links is False
    assert settings.frontend_base_url == ""


def test_production_rejects_enabled_development_invitation_links(monkeypatch):
    configure_environment(monkeypatch, "production")

    monkeypatch.setenv(
        "ATS_ALLOW_DEVELOPMENT_INVITATION_LINKS",
        "true",
    )

    with pytest.raises(
        RuntimeError,
        match="cannot be enabled in production",
    ):
        load_auth_settings()


def test_invalid_frontend_url_is_rejected(monkeypatch):
    configure_environment(monkeypatch, "development")

    monkeypatch.setenv(
        "ATS_FRONTEND_BASE_URL",
        "ftp://127.0.0.1:5173",
    )

    with pytest.raises(
        RuntimeError,
        match="valid origin",
    ):
        load_auth_settings()


def test_frontend_url_with_path_is_rejected(monkeypatch):
    configure_environment(monkeypatch, "development")

    monkeypatch.setenv(
        "ATS_FRONTEND_BASE_URL",
        "http://127.0.0.1:5173/invitation",
    )

    with pytest.raises(
        RuntimeError,
        match="valid origin",
    ):
        load_auth_settings()


def test_production_rejects_http_frontend_url(monkeypatch):
    configure_environment(monkeypatch, "production")

    monkeypatch.setenv(
        "ATS_FRONTEND_BASE_URL",
        "http://app.example.com",
    )

    with pytest.raises(
        RuntimeError,
        match="HTTPS is required",
    ):
        load_auth_settings()
