import os
import re
from dataclasses import dataclass


def _read_int(
    name: str,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    raw_value = os.environ.get(name, str(default))

    if not isinstance(raw_value, str) or not re.fullmatch(
        r"[0-9]+",
        raw_value,
    ):
        raise RuntimeError(
            f"{name} must be a valid positive integer."
        )

    value = int(raw_value)

    if not minimum <= value <= maximum:
        raise RuntimeError(
            f"{name} is outside the allowed range."
        )

    return value


@dataclass(frozen=True)
class ExecutionSettings:
    memory_limit_mb: int
    cpu_rate_percent: int
    active_process_limit: int
    worker_authorization_timeout_seconds: int
    process_terminate_grace_seconds: int
    windows_taskkill_timeout_seconds: int
    default_timeout_ms: int


def load_execution_settings() -> ExecutionSettings:
    return ExecutionSettings(
        memory_limit_mb=_read_int(
            "ATS_EXECUTION_MEMORY_LIMIT_MB",
            2048,
            256,
            16384,
        ),
        cpu_rate_percent=_read_int(
            "ATS_EXECUTION_CPU_RATE_PERCENT",
            50,
            1,
            100,
        ),
        active_process_limit=_read_int(
            "ATS_EXECUTION_ACTIVE_PROCESS_LIMIT",
            20,
            1,
            256,
        ),
        worker_authorization_timeout_seconds=_read_int(
            "ATS_EXECUTION_WORKER_AUTH_TIMEOUT_SECONDS",
            30,
            1,
            300,
        ),
        process_terminate_grace_seconds=_read_int(
            "ATS_EXECUTION_TERMINATE_GRACE_SECONDS",
            2,
            1,
            60,
        ),
        windows_taskkill_timeout_seconds=_read_int(
            "ATS_EXECUTION_TASKKILL_TIMEOUT_SECONDS",
            8,
            1,
            60,
        ),
        default_timeout_ms=_read_int(
            "ATS_EXECUTION_DEFAULT_TIMEOUT_MS",
            10000,
            1000,
            300000,
        ),
    )


EXECUTION_SETTINGS = load_execution_settings()
