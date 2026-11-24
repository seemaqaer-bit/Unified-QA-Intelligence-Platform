import pytest

from backend.execution.config import load_execution_settings


EXECUTION_ENVIRONMENT_VARIABLES = (
    "ATS_EXECUTION_MEMORY_LIMIT_MB",
    "ATS_EXECUTION_CPU_RATE_PERCENT",
    "ATS_EXECUTION_ACTIVE_PROCESS_LIMIT",
    "ATS_EXECUTION_WORKER_AUTH_TIMEOUT_SECONDS",
    "ATS_EXECUTION_TERMINATE_GRACE_SECONDS",
    "ATS_EXECUTION_TASKKILL_TIMEOUT_SECONDS",
    "ATS_EXECUTION_DEFAULT_TIMEOUT_MS",
)


@pytest.fixture(autouse=True)
def clear_execution_environment(monkeypatch):
    for name in EXECUTION_ENVIRONMENT_VARIABLES:
        monkeypatch.delenv(name, raising=False)


def test_default_execution_settings():
    settings = load_execution_settings()

    assert settings.memory_limit_mb == 2048
    assert settings.cpu_rate_percent == 50
    assert settings.active_process_limit == 20
    assert settings.worker_authorization_timeout_seconds == 30
    assert settings.process_terminate_grace_seconds == 2
    assert settings.windows_taskkill_timeout_seconds == 8
    assert settings.default_timeout_ms == 10000


def test_custom_execution_settings(monkeypatch):
    monkeypatch.setenv("ATS_EXECUTION_MEMORY_LIMIT_MB", "4096")
    monkeypatch.setenv("ATS_EXECUTION_CPU_RATE_PERCENT", "75")
    monkeypatch.setenv("ATS_EXECUTION_ACTIVE_PROCESS_LIMIT", "30")
    monkeypatch.setenv("ATS_EXECUTION_WORKER_AUTH_TIMEOUT_SECONDS", "45")
    monkeypatch.setenv("ATS_EXECUTION_TERMINATE_GRACE_SECONDS", "5")
    monkeypatch.setenv("ATS_EXECUTION_TASKKILL_TIMEOUT_SECONDS", "12")
    monkeypatch.setenv("ATS_EXECUTION_DEFAULT_TIMEOUT_MS", "20000")

    settings = load_execution_settings()

    assert settings.memory_limit_mb == 4096
    assert settings.cpu_rate_percent == 75
    assert settings.active_process_limit == 30
    assert settings.worker_authorization_timeout_seconds == 45
    assert settings.process_terminate_grace_seconds == 5
    assert settings.windows_taskkill_timeout_seconds == 12
    assert settings.default_timeout_ms == 20000


@pytest.mark.parametrize(
    "name,value",
    [
        ("ATS_EXECUTION_MEMORY_LIMIT_MB", "invalid"),
        ("ATS_EXECUTION_MEMORY_LIMIT_MB", "256.5"),
        ("ATS_EXECUTION_MEMORY_LIMIT_MB", "-1"),
        ("ATS_EXECUTION_MEMORY_LIMIT_MB", "255"),
        ("ATS_EXECUTION_MEMORY_LIMIT_MB", "16385"),
        ("ATS_EXECUTION_CPU_RATE_PERCENT", "0"),
        ("ATS_EXECUTION_CPU_RATE_PERCENT", "101"),
        ("ATS_EXECUTION_ACTIVE_PROCESS_LIMIT", "0"),
        ("ATS_EXECUTION_ACTIVE_PROCESS_LIMIT", "257"),
        ("ATS_EXECUTION_ACTIVE_PROCESS_LIMIT", "20.5"),
        ("ATS_EXECUTION_WORKER_AUTH_TIMEOUT_SECONDS", "0"),
        ("ATS_EXECUTION_WORKER_AUTH_TIMEOUT_SECONDS", "301"),
        ("ATS_EXECUTION_TERMINATE_GRACE_SECONDS", "0"),
        ("ATS_EXECUTION_TERMINATE_GRACE_SECONDS", "61"),
        ("ATS_EXECUTION_TASKKILL_TIMEOUT_SECONDS", "0"),
        ("ATS_EXECUTION_TASKKILL_TIMEOUT_SECONDS", "61"),
        ("ATS_EXECUTION_DEFAULT_TIMEOUT_MS", "invalid"),
        ("ATS_EXECUTION_DEFAULT_TIMEOUT_MS", "-1"),
        ("ATS_EXECUTION_DEFAULT_TIMEOUT_MS", "999"),
        ("ATS_EXECUTION_DEFAULT_TIMEOUT_MS", "300001"),
    ],
)
def test_invalid_execution_settings_are_rejected(
    monkeypatch,
    name,
    value,
):
    monkeypatch.setenv(name, value)

    with pytest.raises(RuntimeError):
        load_execution_settings()


def test_execution_settings_are_immutable():
    settings = load_execution_settings()

    with pytest.raises(AttributeError):
        settings.memory_limit_mb = 1024

    with pytest.raises(AttributeError):
        settings.default_timeout_ms = 5000
