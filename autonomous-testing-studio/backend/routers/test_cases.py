import json
import sqlite3
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from backend.database import get_connection
from backend.generators.test_case_generator import generate_test_cases


router = APIRouter(
    prefix="/api/projects/{project_id}/test-cases",
    tags=["Test Cases"]
)


class TestCaseReview(BaseModel):
    decision: Literal["approved", "rejected"]
    reviewer: str = Field(min_length=2, max_length=100)
    comment: str | None = Field(default=None, max_length=2000)

    @field_validator("reviewer")
    @classmethod
    def validate_reviewer(cls, value):
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Reviewer name must contain at least 2 characters.")
        return value

    @field_validator("comment")
    @classmethod
    def normalize_comment(cls, value):
        return value.strip() if value else None


def serialize_test_case(row):
    item = dict(row)

    if item.get("test_steps"):
        try:
            item["test_steps"] = json.loads(item["test_steps"])
        except (TypeError, json.JSONDecodeError):
            pass

    return item


@router.post("/generate/{requirement_id}")
def generate_for_requirement(project_id: int, requirement_id: int):

    with get_connection() as conn:
        requirement = conn.execute("""
            SELECT *
            FROM extracted_requirements
            WHERE id = ? AND project_id = ?
        """, (requirement_id, project_id)).fetchone()

        if not requirement:
            raise HTTPException(
                status_code=404,
                detail="Requirement not found in this project."
            )

        if requirement["review_status"] != "approved":
            raise HTTPException(
                status_code=409,
                detail="Only approved requirements can generate test cases."
            )

        criteria = conn.execute("""
            SELECT id, criterion_key, description
            FROM acceptance_criteria
            WHERE requirement_id = ?
            ORDER BY id
        """, (requirement_id,)).fetchall()

        if not criteria:
            raise HTTPException(
                status_code=400,
                detail="No acceptance criteria found for this requirement."
            )

        requirement_data = dict(requirement)
        criteria_data = [dict(row) for row in criteria]
        criteria_by_id = {
            item["id"]: item for item in criteria_data
        }

        try:
            generated_cases = generate_test_cases(
                requirement_data,
                criteria_data
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        inserted_cases = []
        updated_cases = []
        skipped_cases = []
        seen_scenario_keys = set()

        for case in generated_cases:
            criterion_id = case.get("criterion_id")
            scenario_code = case.get("scenario_code")

            if (
                not isinstance(criterion_id, int)
                or isinstance(criterion_id, bool)
                or not isinstance(scenario_code, str)
                or not scenario_code.strip()
            ):
                skipped_cases.append({
                    "title": case.get("title"),
                    "criterion_id": criterion_id,
                    "scenario_code": scenario_code,
                    "reason": "Missing or invalid scenario identity."
                })
                continue

            criterion = criteria_by_id.get(criterion_id)

            if not criterion:
                skipped_cases.append({
                    "title": case.get("title"),
                    "criterion_id": criterion_id,
                    "scenario_code": scenario_code,
                    "reason": "No matching acceptance criterion found."
                })
                continue

            scenario_key = f"v1:{scenario_code.strip()}"

            scenario_identity = (criterion_id, scenario_key)

            if scenario_identity in seen_scenario_keys:
                skipped_cases.append({
                    "title": case.get("title"),
                    "criterion_id": criterion_id,
                    "scenario_key": scenario_key,
                    "reason": "Duplicate scenario in this generation request."
                })
                continue

            seen_scenario_keys.add(scenario_identity)

            existing = conn.execute("""
                SELECT id, title, review_status
                FROM test_cases
                WHERE project_id = ?
                  AND requirement_id = ?
                  AND acceptance_criterion_id = ?
                  AND scenario_key = ?
                ORDER BY id DESC
                LIMIT 1
            """, (
                project_id,
                requirement_id,
                criterion_id,
                scenario_key
            )).fetchone()

            if existing:
                if existing["review_status"] != "pending":
                    skipped_cases.append({
                        "id": existing["id"],
                        "title": existing["title"],
                        "review_status": existing["review_status"],
                        "scenario_key": scenario_key,
                        "reason": "Reviewed test case was preserved."
                    })
                    continue

                conn.execute("""
                    UPDATE test_cases
                    SET title = ?,
                        preconditions = ?,
                        test_steps = ?,
                        test_data = ?,
                        expected_result = ?,
                        priority = ?,
                        status = 'draft'
                    WHERE id = ?
                """, (
                    case["title"],
                    case["preconditions"],
                    json.dumps(case["test_steps"]),
                    case["test_data"],
                    case["expected_result"],
                    case["priority"],
                    existing["id"]
                ))

                updated_cases.append({
                    "id": existing["id"],
                    "title": case["title"],
                    "criterion_key": criterion["criterion_key"],
                    "test_type": case["test_type"],
                    "scenario_key": scenario_key,
                    "review_status": "pending"
                })
                continue

            cursor = conn.execute("""
                INSERT INTO test_cases (
                    project_id,
                    requirement_id,
                    acceptance_criterion_id,
                    scenario_key,
                    title,
                    preconditions,
                    test_steps,
                    test_data,
                    expected_result,
                    status,
                    test_type,
                    priority,
                    review_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, 'pending')
            """, (
                project_id,
                requirement_id,
                criterion_id,
                scenario_key,
                case["title"],
                case["preconditions"],
                json.dumps(case["test_steps"]),
                case["test_data"],
                case["expected_result"],
                case["test_type"],
                case["priority"]
            ))

            inserted_cases.append({
                "id": cursor.lastrowid,
                "title": case["title"],
                "criterion_key": criterion["criterion_key"],
                "test_type": case["test_type"],
                "scenario_key": scenario_key,
                "review_status": "pending"
            })

        return {
            "project_id": project_id,
            "requirement_id": requirement_id,
            "generated_count": len(generated_cases),
            "inserted_count": len(inserted_cases),
            "updated_count": len(updated_cases),
            "skipped_count": len(skipped_cases),
            "inserted_cases": inserted_cases,
            "updated_cases": updated_cases,
            "skipped_cases": skipped_cases
        }
@router.get("/")
def list_test_cases(
    project_id: int,
    requirement_id: int | None = None,
    review_status: Literal["pending", "approved", "rejected"] | None = None
):
    query = """
        SELECT
            tc.*,
            er.requirement_key,
            ac.criterion_key,
            ac.description AS acceptance_criterion
        FROM test_cases tc
        LEFT JOIN extracted_requirements er
            ON tc.requirement_id = er.id
        LEFT JOIN acceptance_criteria ac
            ON tc.acceptance_criterion_id = ac.id
        WHERE tc.project_id = ?
    """

    params = [project_id]

    if requirement_id is not None:
        query += " AND tc.requirement_id = ?"
        params.append(requirement_id)

    if review_status is not None:
        query += " AND tc.review_status = ?"
        params.append(review_status)

    query += " ORDER BY tc.id"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()

    return {
        "project_id": project_id,
        "count": len(rows),
        "test_cases": [serialize_test_case(row) for row in rows]
    }


@router.post("/{test_case_id}/review")
def review_test_case(
    project_id: int,
    test_case_id: int,
    payload: TestCaseReview
):
    if payload.decision == "rejected" and not payload.comment:
        raise HTTPException(
            status_code=422,
            detail="A comment is required when rejecting a test case."
        )

    with get_connection() as conn:
        test_case = conn.execute("""
            SELECT id, review_status
            FROM test_cases
            WHERE id = ? AND project_id = ?
        """, (test_case_id, project_id)).fetchone()

        if not test_case:
            raise HTTPException(
                status_code=404,
                detail="Test case not found in this project."
            )

        if test_case["review_status"] != "pending":
            raise HTTPException(
                status_code=409,
                detail="Only pending test cases can be reviewed."
            )

        reviewed_at = datetime.now().isoformat(timespec="seconds")

        conn.execute("""
            UPDATE test_cases
            SET review_status = ?,
                reviewer = ?,
                review_comment = ?,
                reviewed_at = ?
            WHERE id = ?
        """, (
            payload.decision,
            payload.reviewer,
            payload.comment,
            reviewed_at,
            test_case_id
        ))
        conn.execute("""
            INSERT INTO test_case_reviews (
                test_case_id,
                decision,
                reviewer,
                comment,
                reviewed_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            test_case_id,
            payload.decision,
            payload.reviewer,
            payload.comment,
            reviewed_at
        ))
        return {
            "message": f"Test case {payload.decision} successfully.",
            "test_case_id": test_case_id,
            "review_status": payload.decision,
            "reviewer": payload.reviewer,
            "reviewed_at": reviewed_at
        }

@router.get("/{test_case_id}/review-history")
def get_test_case_review_history(
    project_id: int,
    test_case_id: int
):
    with get_connection() as conn:
        test_case = conn.execute("""
            SELECT id
            FROM test_cases
            WHERE id = ? AND project_id = ?
        """, (test_case_id, project_id)).fetchone()

        if not test_case:
            raise HTTPException(
                status_code=404,
                detail="Test case not found in this project."
            )

        rows = conn.execute("""
            SELECT
                id,
                test_case_id,
                decision,
                reviewer,
                comment,
                reviewed_at
            FROM test_case_reviews
            WHERE test_case_id = ?
            ORDER BY reviewed_at DESC, id DESC
        """, (test_case_id,)).fetchall()

    return {
        "project_id": project_id,
        "test_case_id": test_case_id,
        "count": len(rows),
        "review_history": [dict(row) for row in rows]
    }
@router.get("/rtm-coverage")
def get_rtm_coverage(project_id: int):

    with get_connection() as conn:

        # All requirements for the project.
        requirement_rows = conn.execute("""
            SELECT
                er.id,
                er.requirement_key,
                er.title,
                er.review_status,
                COUNT(DISTINCT tc.id) AS test_case_count,
                COUNT(
                    DISTINCT CASE
                        WHEN tc.review_status = 'approved'
                        THEN tc.id
                    END
                ) AS approved_test_case_count
            FROM extracted_requirements er
            LEFT JOIN test_cases tc
                ON tc.requirement_id = er.id
                AND tc.project_id = er.project_id
            WHERE er.project_id = ?
            GROUP BY er.id
            ORDER BY er.id
        """, (project_id,)).fetchall()

        requirements = [dict(row) for row in requirement_rows]

        # Only approved requirements are in RTM coverage scope.
        in_scope_requirements = [
            item for item in requirements
            if item["review_status"] == "approved"
        ]

        # Acceptance criteria belonging to approved requirements.
        criterion_rows = conn.execute("""
            SELECT
                ac.id,
                ac.requirement_id,
                ac.criterion_key,
                ac.description,
                er.requirement_key,
                er.title AS requirement_title,
                COUNT(DISTINCT tc.id) AS test_case_count,
                COUNT(
                    DISTINCT CASE
                        WHEN tc.review_status = 'approved'
                        THEN tc.id
                    END
                ) AS approved_test_case_count
            FROM acceptance_criteria ac
            JOIN extracted_requirements er
                ON er.id = ac.requirement_id
            LEFT JOIN test_cases tc
                ON tc.acceptance_criterion_id = ac.id
                AND tc.requirement_id = ac.requirement_id
                AND tc.project_id = er.project_id
            WHERE er.project_id = ?
                AND er.review_status = 'approved'
            GROUP BY ac.id
            ORDER BY ac.id
        """, (project_id,)).fetchall()

        criteria = [dict(row) for row in criterion_rows]

    def coverage_percentage(covered, total):
        if total == 0:
            return 0.0

        return round((covered / total) * 100, 2)

    requirements_with_test_cases = [
        item for item in in_scope_requirements
        if item["test_case_count"] > 0
    ]

    requirements_with_approved_test_cases = [
        item for item in in_scope_requirements
        if item["approved_test_case_count"] > 0
    ]

    criteria_with_test_cases = [
        item for item in criteria
        if item["test_case_count"] > 0
    ]

    criteria_with_approved_test_cases = [
        item for item in criteria
        if item["approved_test_case_count"] > 0
    ]

    summary = {
        "total_requirements": len(requirements),
        "in_scope_requirements": len(in_scope_requirements),

        "requirements_with_test_cases": len(
            requirements_with_test_cases
        ),

        "requirements_with_approved_test_cases": len(
            requirements_with_approved_test_cases
        ),

        "generated_requirement_coverage_percent": coverage_percentage(
            len(requirements_with_test_cases),
            len(in_scope_requirements)
        ),

        "approved_requirement_coverage_percent": coverage_percentage(
            len(requirements_with_approved_test_cases),
            len(in_scope_requirements)
        ),

        "acceptance_criteria_count": len(criteria),

        "acceptance_criteria_with_test_cases": len(
            criteria_with_test_cases
        ),

        "acceptance_criteria_with_approved_test_cases": len(
            criteria_with_approved_test_cases
        ),

        "generated_acceptance_criteria_coverage_percent": coverage_percentage(
            len(criteria_with_test_cases),
            len(criteria)
        ),

        "approved_acceptance_criteria_coverage_percent": coverage_percentage(
            len(criteria_with_approved_test_cases),
            len(criteria)
        )
    }

    return {
        "project_id": project_id,
        "summary": summary,

        "requirements_without_approved_test_cases": [
            item for item in in_scope_requirements
            if item["approved_test_case_count"] == 0
        ],

        "acceptance_criteria_without_test_cases": [
            item for item in criteria
            if item["test_case_count"] == 0
        ],

        "acceptance_criteria_without_approved_test_cases": [
            item for item in criteria
            if item["approved_test_case_count"] == 0
        ]
    }