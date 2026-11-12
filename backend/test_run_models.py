
from typing import Literal

from pydantic import BaseModel, Field


class TestResult(BaseModel):
    __test__ = False
    test_id: str
    name: str
    status: Literal[
        "passed",
        "failed",
        "skipped",
        "timed_out",
        "error",
        "flaky",
        "unknown",
    ]

    duration_ms: int = Field(default=0, ge=0)
    retry_count: int = Field(default=0, ge=0)

    failure_category: str | None = None
    error_message: str | None = None
    stack_trace: str | None = None

    source_file: str | None = None
    line_number: int | None = None
    column_number: int | None = None

    # Optional RTM integration
    rtm_test_case_key: str | None = None


class TestRun(BaseModel):
    __test__ = False
    project: str
    run_id: str
    framework: str = Field(min_length=1)
    environment: str
    tests: list[TestResult]


STATUSES = [
    "passed",
    "failed",
    "skipped",
    "timed_out",
    "error",
    "flaky",
    "unknown",
]
