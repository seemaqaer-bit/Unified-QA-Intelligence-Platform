
from typing import Literal

from pydantic import BaseModel, Field


TestStatus = Literal[
    "passed",
    "failed",
    "skipped",
    "timed_out",
    "error",
    "flaky",
    "unknown"
]


class NormalizedTestResult(BaseModel):
    test_id: str = Field(min_length=1)
    name: str = Field(min_length=1)

    status: TestStatus

    duration_ms: int = Field(default=0, ge=0)
    retry_count: int = Field(default=0, ge=0)

    failure_category: str | None = None
    error_message: str | None = None
    stack_trace: str | None = None

    rtm_test_case_key: str | None = None
    source_file: str | None = None
    line_number: int | None = None
    column_number: int | None = None


class NormalizedTestRun(BaseModel):
    project: str = Field(min_length=1)
    run_id: str = Field(min_length=1)

    framework: str = Field(min_length=1)
    environment: str = Field(min_length=1)

    tests: list[NormalizedTestResult]


