
import json
import re
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from backend.database import get_connection


router = APIRouter(
    prefix="/api/projects/{project_id}/test-cases",
    tags=["Playwright Execution Steps"]
)


class ExecutionStep(BaseModel):
    action: Literal[
        "navigate",
        "fill",
        "click",
        "expect_visible",
        "expect_text",
        "expect_url"
    ]

    selector: str | None = Field(default=None, max_length=500)
    value: str | None = Field(default=None, max_length=2000)
    value_env: str | None = Field(default=None, max_length=100)
    text: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_action_fields(self):

        selector_actions = {
            "fill",
            "click",
            "expect_visible",
            "expect_text"
        }

        if self.action in selector_actions:
            if not self.selector or not self.selector.strip():
                raise ValueError(
                    f"{self.action} requires an element selector."
                )

        # Fill actions must use exactly one input source.
        if self.action == "fill":

            has_literal_value = self.value is not None
            has_environment_reference = self.value_env is not None

            if has_literal_value == has_environment_reference:
                raise ValueError(
                    "Fill action requires exactly one of value or value_env."
                )

            if self.value is not None and not self.value.strip():
                raise ValueError("Input value cannot be empty.")

            if self.value_env is not None:

                if not re.fullmatch(
                    r"[A-Z_][A-Z0-9_]*",
                    self.value_env
                ):
                    raise ValueError(
                        "Environment variable names must use uppercase "
                        "letters, numbers and underscores."
                    )

            # Never allow literal values for sensitive fields.
            if re.search(
                r"password|passwd|secret|token|api[_-]?key",
                self.selector,
                re.IGNORECASE
            ):
                if self.value_env is None:
                    raise ValueError(
                        "Sensitive fields must use value_env. "
                        "Do not store credentials directly in test steps."
                    )

        elif self.value_env is not None:
            raise ValueError(
                "value_env is supported only for fill actions."
            )

        if self.action == "navigate":
            if not self.value or not self.value.startswith("/"):
                raise ValueError(
                    "Navigate must use a relative application path, "
                    "such as /login."
                )

        if self.action == "expect_url":
            if not self.value or not self.value.strip():
                raise ValueError(
                    "URL assertion requires an expected value."
                )

            if self.value.startswith(("http://", "https://")):
                raise ValueError(
                    "URL assertions must use a relative path "
                    "or expected URL text."
                )

        if self.action == "expect_text":
            if not self.text or not self.text.strip():
                raise ValueError(
                    "Text assertion requires expected text."
                )

        return self


class ExecutionStepsPayload(BaseModel):
    execution_steps: list[ExecutionStep] = Field(
        min_length=1,
        max_length=100
    )

    @model_validator(mode="after")
    def require_assertion(self):

        assertion_actions = {
            "expect_visible",
            "expect_text",
            "expect_url"
        }

        if not any(
            step.action in assertion_actions
            for step in self.execution_steps
        ):
            raise ValueError(
                "At least one expected-result assertion is required."
            )

        return self


@router.get("/{test_case_id}/execution-steps")
def get_execution_steps(project_id: int, test_case_id: int):

    with get_connection() as conn:

        test_case = conn.execute(
            """
            SELECT id, execution_steps, review_status
            FROM test_cases
            WHERE id = ? AND project_id = ?
            """,
            (test_case_id, project_id)
        ).fetchone()

        if test_case is None:
            raise HTTPException(
                status_code=404,
                detail="Test case not found in this project."
            )

        try:
            steps = json.loads(
                test_case["execution_steps"] or "[]"
            )
        except json.JSONDecodeError:
            steps = []

        return {
            "project_id": project_id,
            "test_case_id": test_case_id,
            "review_status": test_case["review_status"],
            "execution_steps": steps
        }


@router.put("/{test_case_id}/execution-steps")
def save_execution_steps(
    project_id: int,
    test_case_id: int,
    payload: ExecutionStepsPayload
):

    with get_connection() as conn:

        test_case = conn.execute(
            """
            SELECT id, execution_steps, review_status
            FROM test_cases
            WHERE id = ? AND project_id = ?
            """,
            (test_case_id, project_id)
        ).fetchone()

        if test_case is None:
            raise HTTPException(
                status_code=404,
                detail="Test case not found in this project."
            )

        new_steps = [
            step.model_dump(exclude_none=True)
            for step in payload.execution_steps
        ]

        new_json = json.dumps(
            new_steps,
            ensure_ascii=False
        )

        try:
            old_steps = json.loads(
                test_case["execution_steps"] or "[]"
            )
        except json.JSONDecodeError:
            old_steps = []

        changed = old_steps != new_steps

        if changed:

            conn.execute(
                """
                UPDATE test_cases
                SET execution_steps = ?,
                    review_status = 'pending',
                    reviewer = NULL,
                    review_comment = NULL,
                    reviewed_at = NULL,
                    status = 'draft'
                WHERE id = ? AND project_id = ?
                """,
                (new_json, test_case_id, project_id)
            )

        return {
            "project_id": project_id,
            "test_case_id": test_case_id,
            "execution_steps": new_steps,
            "changed": changed,
            "review_status": (
                "pending" if changed else test_case["review_status"]
            ),
            "message": (
                "Execution steps saved. QA review is required."
                if changed
                else "Execution steps are unchanged."
            )
        }
