from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from backend.reports.qa_health_pdf import build_qa_health_pdf

from backend.database import get_connection



router = APIRouter(
    prefix="/api/projects/{project_id}/analytics",
    tags=["Execution Analytics"]
)


@router.get("/overview")
def get_execution_analytics(
    project_id: int,
    days: int = Query(default=30, ge=1, le=365)
):

    date_modifier = f"-{days} days"

    with get_connection() as conn:

        project = conn.execute(
            "SELECT id, name FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found."
            )

        summary = conn.execute(
            """
            SELECT
                COUNT(DISTINCT te.id) AS total_executions,
                COUNT(xr.id) AS total_test_results,

                COALESCE(SUM(
                    CASE WHEN xr.status = 'passed' THEN 1 ELSE 0 END
                ), 0) AS passed_count,

                COALESCE(SUM(
                    CASE WHEN xr.status = 'failed' THEN 1 ELSE 0 END
                ), 0) AS failed_count,

                COALESCE(SUM(
                    CASE WHEN xr.status = 'timed_out' THEN 1 ELSE 0 END
                ), 0) AS timed_out_count,

                COALESCE(SUM(
                    CASE WHEN xr.status = 'error' THEN 1 ELSE 0 END
                ), 0) AS error_count,

                COALESCE(SUM(
                    CASE WHEN xr.status = 'skipped' THEN 1 ELSE 0 END
                ), 0) AS skipped_count

            FROM test_executions te

            LEFT JOIN execution_results xr
                ON xr.execution_id = te.id

            WHERE te.project_id = ?
              AND date(COALESCE(te.started_at, te.created_at))
                  >= date('now', ?)
            """,
            (project_id, date_modifier)
        ).fetchone()

        summary_data = dict(summary)

        completed_results = summary_data["total_test_results"]

        success_rate = (
            round(
                summary_data["passed_count"]
                / completed_results * 100,
                2
            )
            if completed_results else None
        )

        failure_count = (
            summary_data["failed_count"]
            + summary_data["timed_out_count"]
            + summary_data["error_count"]
        )

        failure_rate = (
            round(
                failure_count / completed_results * 100,
                2
            )
            if completed_results else None
        )

        trends = conn.execute(
            """
            SELECT
                date(COALESCE(te.started_at, te.created_at))
                    AS execution_date,

                COUNT(DISTINCT te.id) AS execution_count,
                COUNT(xr.id) AS test_count,

                COALESCE(SUM(
                    CASE WHEN xr.status = 'passed' THEN 1 ELSE 0 END
                ), 0) AS passed_count,

                COALESCE(SUM(
                    CASE WHEN xr.status = 'failed' THEN 1 ELSE 0 END
                ), 0) AS failed_count,

                COALESCE(SUM(
                    CASE WHEN xr.status = 'timed_out' THEN 1 ELSE 0 END
                ), 0) AS timed_out_count,

                COALESCE(SUM(
                    CASE WHEN xr.status = 'error' THEN 1 ELSE 0 END
                ), 0) AS error_count

            FROM test_executions te

            LEFT JOIN execution_results xr
                ON xr.execution_id = te.id

            WHERE te.project_id = ?
              AND date(COALESCE(te.started_at, te.created_at))
                  >= date('now', ?)

            GROUP BY date(COALESCE(te.started_at, te.created_at))

            ORDER BY execution_date ASC
            """,
            (project_id, date_modifier)
        ).fetchall()

        return {
            "project_id": project_id,
            "project_name": project["name"],
            "period_days": days,
            "summary": {
                **summary_data,
                "failure_count": failure_count,
                "success_rate": success_rate,
                "failure_rate": failure_rate
            },
            "daily_trends": [
                dict(row) for row in trends
            ],
            "message": "Execution analytics generated successfully."
        }


@router.get("/failure-hotspots")
def get_failure_hotspots(
    project_id: int,
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=10, ge=1, le=50)
):

    date_modifier = f"-{days} days"

    with get_connection() as conn:

        project = conn.execute(
            "SELECT id, name FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found."
            )

        rows = conn.execute(
            """
            SELECT
                xr.test_case_id,
                COALESCE(tc.title, 'Unknown test case') AS test_case_title,

                COUNT(*) AS failure_count,

                SUM(
                    CASE WHEN xr.status = 'failed' THEN 1 ELSE 0 END
                ) AS failed_count,

                SUM(
                    CASE WHEN xr.status = 'timed_out' THEN 1 ELSE 0 END
                ) AS timed_out_count,

                SUM(
                    CASE WHEN xr.status = 'error' THEN 1 ELSE 0 END
                ) AS error_count,

                MAX(xr.created_at) AS last_failure_at

            FROM execution_results xr

            JOIN test_executions te
                ON te.id = xr.execution_id

            LEFT JOIN test_cases tc
                ON tc.id = xr.test_case_id

            WHERE te.project_id = ?
              AND xr.status IN ('failed', 'timed_out', 'error')
              AND date(COALESCE(te.started_at, te.created_at))
                  >= date('now', ?)

            GROUP BY xr.test_case_id, tc.title

            ORDER BY failure_count DESC, last_failure_at DESC

            LIMIT ?
            """,
            (project_id, date_modifier, limit)
        ).fetchall()

        return {
            "project_id": project_id,
            "project_name": project["name"],
            "period_days": days,
            "failure_hotspots": [
                dict(row) for row in rows
            ],
            "total_hotspots": len(rows),
            "message": "Failure analytics generated successfully."
        }

@router.get("/requirement-coverage")
def get_requirement_coverage(project_id: int):

    with get_connection() as conn:

        project = conn.execute(
            "SELECT id, name FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found."
            )

        requirement_rows = conn.execute(
            """
            SELECT
                id,
                requirement_key,
                title,
                review_status
            FROM extracted_requirements
            WHERE project_id = ?
            ORDER BY id
            """,
            (project_id,)
        ).fetchall()

        requirements = {}

        for row in requirement_rows:
            requirements[row["id"]] = {
                "requirement_id": row["id"],
                "requirement_key": row["requirement_key"],
                "title": row["title"],
                "review_status": row["review_status"],
                "criteria": [],
                "total_criteria": 0,
                "linked_criteria": 0,
                "approved_covered_criteria": 0,
                "uncovered_criteria": 0,
                "pending_test_cases": 0,
                "approved_test_cases": 0,
                "rejected_test_cases": 0
            }

        criterion_rows = conn.execute(
            """
            SELECT
                er.id AS requirement_id,
                ac.id AS criterion_id,
                ac.criterion_key,
                ac.description,
                tc.id AS test_case_id,
                tc.review_status AS test_case_review_status

            FROM extracted_requirements er

            JOIN acceptance_criteria ac
                ON ac.requirement_id = er.id

            LEFT JOIN test_cases tc
                ON tc.acceptance_criterion_id = ac.id
                AND tc.requirement_id = er.id
                AND tc.project_id = er.project_id

            WHERE er.project_id = ?

            ORDER BY er.id, ac.id, tc.id
            """,
            (project_id,)
        ).fetchall()

        # Group test cases under their acceptance criteria.
        criteria_map = {}

        for row in criterion_rows:

            criterion_id = row["criterion_id"]

            if criterion_id not in criteria_map:
                criteria_map[criterion_id] = {
                    "requirement_id": row["requirement_id"],
                    "criterion_id": criterion_id,
                    "criterion_key": row["criterion_key"],
                    "description": row["description"],
                    "test_case_ids": set(),
                    "approved_ids": set(),
                    "pending_ids": set(),
                    "rejected_ids": set()
                }

            criterion = criteria_map[criterion_id]
            test_case_id = row["test_case_id"]
            review_status = row["test_case_review_status"]

            if test_case_id is not None:

                criterion["test_case_ids"].add(test_case_id)

                if review_status == "approved":
                    criterion["approved_ids"].add(test_case_id)

                elif review_status == "pending":
                    criterion["pending_ids"].add(test_case_id)

                elif review_status == "rejected":
                    criterion["rejected_ids"].add(test_case_id)

        # Calculate criterion-level coverage.
        for criterion in criteria_map.values():

            linked_count = len(criterion["test_case_ids"])
            approved_count = len(criterion["approved_ids"])

            if approved_count > 0:
                coverage_status = "covered"

            elif linked_count > 0:
                coverage_status = "needs_review"

            else:
                coverage_status = "uncovered"

            requirement = requirements[criterion["requirement_id"]]

            requirement["total_criteria"] += 1

            if linked_count > 0:
                requirement["linked_criteria"] += 1

            if approved_count > 0:
                requirement["approved_covered_criteria"] += 1

            requirement["criteria"].append({
                "criterion_id": criterion["criterion_id"],
                "criterion_key": criterion["criterion_key"],
                "description": criterion["description"],
                "linked_test_cases": linked_count,
                "approved_test_cases": approved_count,
                "pending_test_cases": len(criterion["pending_ids"]),
                "rejected_test_cases": len(criterion["rejected_ids"]),
                "coverage_status": coverage_status
            })

        # Count all test cases by requirement, including cases
        # that do not currently have an acceptance-criterion link.
        test_case_rows = conn.execute(
            """
            SELECT
                requirement_id,
                review_status,
                COUNT(*) AS total
            FROM test_cases
            WHERE project_id = ?
            GROUP BY requirement_id, review_status
            """,
            (project_id,)
        ).fetchall()

        for row in test_case_rows:

            requirement_id = row["requirement_id"]

            if requirement_id not in requirements:
                continue

            status = row["review_status"]
            count = row["total"]

            if status == "approved":
                requirements[requirement_id]["approved_test_cases"] += count

            elif status == "pending":
                requirements[requirement_id]["pending_test_cases"] += count

            elif status == "rejected":
                requirements[requirement_id]["rejected_test_cases"] += count

        # Final requirement-level calculations.
        for requirement in requirements.values():

            total = requirement["total_criteria"]
            linked = requirement["linked_criteria"]
            approved = requirement["approved_covered_criteria"]

            requirement["uncovered_criteria"] = total - approved

            requirement["linked_coverage_percent"] = (
                round(linked / total * 100, 2)
                if total else None
            )

            requirement["approved_coverage_percent"] = (
                round(approved / total * 100, 2)
                if total else None
            )

        result = list(requirements.values())

        # Calculate project-level totals.
        total_criteria = sum(
            item["total_criteria"] for item in result
        )

        linked_criteria = sum(
            item["linked_criteria"] for item in result
        )

        approved_covered = sum(
            item["approved_covered_criteria"] for item in result
        )

        total_test_cases = sum(
            item["approved_test_cases"]
            + item["pending_test_cases"]
            + item["rejected_test_cases"]
            for item in result
        )

        summary = {
            "total_requirements": len(result),

            "approved_requirements": sum(
                1 for item in result
                if item["review_status"] == "approved"
            ),

            "pending_requirements": sum(
                1 for item in result
                if item["review_status"] == "pending"
            ),

            "rejected_requirements": sum(
                1 for item in result
                if item["review_status"] == "rejected"
            ),

            "total_criteria": total_criteria,
            "linked_criteria": linked_criteria,
            "approved_covered_criteria": approved_covered,

            "criteria_needing_approval": linked_criteria - approved_covered,

            "unlinked_criteria": total_criteria - linked_criteria,

            "uncovered_criteria": total_criteria - approved_covered,

            "total_test_cases": total_test_cases,

            "approved_test_cases": sum(
                item["approved_test_cases"] for item in result
            ),

            "pending_test_cases": sum(
                item["pending_test_cases"] for item in result
            ),

            "rejected_test_cases": sum(
                item["rejected_test_cases"] for item in result
            ),

            "linked_coverage_percent": (
                round(linked_criteria / total_criteria * 100, 2)
                if total_criteria else None
            ),

            "approved_coverage_percent": (
                round(approved_covered / total_criteria * 100, 2)
                if total_criteria else None
            )
        }

        return {
            "project_id": project_id,
            "project_name": project["name"],
            "summary": summary,
            "requirements": result,
            "message": "Requirement coverage calculated successfully."
        }

@router.get("/health-report")
def get_project_health_report(
    project_id: int,
    days: int = Query(default=30, ge=1, le=365)
):

    date_modifier = f"-{days} days"

    with get_connection() as conn:

        project = conn.execute(
            """
            SELECT id, name, application_url, environment
            FROM projects
            WHERE id = ?
            """,
            (project_id,)
        ).fetchone()

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found."
            )

        # ------------------------------------------
        # 1. REQUIREMENT AND ACCEPTANCE CRITERIA
        # ------------------------------------------

        coverage_row = conn.execute(
            """
            SELECT
                COUNT(DISTINCT er.id) AS total_requirements,

                COUNT(DISTINCT CASE
                    WHEN er.review_status = 'approved'
                    THEN er.id
                END) AS approved_requirements,

                COUNT(DISTINCT CASE
                    WHEN er.review_status = 'pending'
                    THEN er.id
                END) AS pending_requirements,

                COUNT(DISTINCT CASE
                    WHEN er.review_status = 'rejected'
                    THEN er.id
                END) AS rejected_requirements,

                COUNT(DISTINCT ac.id) AS total_criteria,

                COUNT(DISTINCT CASE
                    WHEN EXISTS (
                        SELECT 1
                        FROM test_cases tc
                        WHERE tc.acceptance_criterion_id = ac.id
                          AND tc.requirement_id = er.id
                          AND tc.project_id = er.project_id
                    )
                    THEN ac.id
                END) AS linked_criteria,

                COUNT(DISTINCT CASE
                    WHEN EXISTS (
                        SELECT 1
                        FROM test_cases tc
                        WHERE tc.acceptance_criterion_id = ac.id
                          AND tc.requirement_id = er.id
                          AND tc.project_id = er.project_id
                          AND tc.review_status = 'approved'
                    )
                    THEN ac.id
                END) AS approved_covered_criteria

            FROM extracted_requirements er

            LEFT JOIN acceptance_criteria ac
                ON ac.requirement_id = er.id

            WHERE er.project_id = ?
            """,
            (project_id,)
        ).fetchone()

        coverage = dict(coverage_row)

        total_criteria = coverage["total_criteria"]
        linked_criteria = coverage["linked_criteria"]
        approved_covered = coverage["approved_covered_criteria"]

        coverage.update({
            "unlinked_criteria": total_criteria - linked_criteria,
            "uncovered_criteria": total_criteria - approved_covered,
            "criteria_needing_approval": (
                linked_criteria - approved_covered
            ),
            "linked_coverage_percent": (
                round(linked_criteria / total_criteria * 100, 2)
                if total_criteria else None
            ),
            "approved_coverage_percent": (
                round(approved_covered / total_criteria * 100, 2)
                if total_criteria else None
            )
        })

        # ------------------------------------------
        # 2. TEST CASE REVIEW PROGRESS
        # ------------------------------------------

        review_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_test_cases,

                SUM(CASE
                    WHEN review_status = 'approved' THEN 1
                    ELSE 0
                END) AS approved_test_cases,

                SUM(CASE
                    WHEN review_status = 'pending' THEN 1
                    ELSE 0
                END) AS pending_test_cases,

                SUM(CASE
                    WHEN review_status = 'rejected' THEN 1
                    ELSE 0
                END) AS rejected_test_cases,

                SUM(CASE
                    WHEN review_status NOT IN (
                        'approved', 'pending', 'rejected'
                    ) THEN 1
                    ELSE 0
                END) AS other_test_cases

            FROM test_cases
            WHERE project_id = ?
            """,
            (project_id,)
        ).fetchone()

        review = {
            key: value or 0
            for key, value in dict(review_row).items()
        }

        review.update({
            "approval_rate": (
                round(
                    review["approved_test_cases"]
                    / review["total_test_cases"] * 100,
                    2
                )
                if review["total_test_cases"] else None
            )
        })

        # ------------------------------------------
        # 3. EXECUTION ANALYTICS
        # ------------------------------------------

        execution_row = conn.execute(
            """
            SELECT
                COUNT(DISTINCT te.id) AS total_executions,
                COUNT(xr.id) AS total_test_results,

                SUM(CASE
                    WHEN xr.status = 'passed' THEN 1 ELSE 0
                END) AS passed_count,

                SUM(CASE
                    WHEN xr.status = 'failed' THEN 1 ELSE 0
                END) AS failed_count,

                SUM(CASE
                    WHEN xr.status = 'timed_out' THEN 1 ELSE 0
                END) AS timed_out_count,

                SUM(CASE
                    WHEN xr.status = 'error' THEN 1 ELSE 0
                END) AS error_count,

                SUM(CASE
                    WHEN xr.status = 'skipped' THEN 1 ELSE 0
                END) AS skipped_count,

                ROUND(AVG(xr.duration_ms), 2) AS average_duration_ms

            FROM test_executions te

            LEFT JOIN execution_results xr
                ON xr.execution_id = te.id

            WHERE te.project_id = ?
              AND date(COALESCE(te.started_at, te.created_at))
                  >= date('now', ?)
            """,
            (project_id, date_modifier)
        ).fetchone()

        execution = {
            key: value or 0
            for key, value in dict(execution_row).items()
        }
        total_results = execution["total_test_results"]

        failure_count = (
            execution["failed_count"]
            + execution["timed_out_count"]
            + execution["error_count"]
        )

        if total_results == 0:
            execution["average_duration_ms"] = None

        execution.update({
            "failure_count": failure_count,

            "success_rate": (
                round(
                    execution["passed_count"]
                    / total_results * 100,
                    2
                )
                if total_results else None
            ),

            "failure_rate": (
                round(
                    failure_count / total_results * 100,
                    2
                )
                if total_results else None
            )
        })

        # ------------------------------------------
        # 4. FAILURE HOTSPOTS
        # ------------------------------------------

        hotspot_rows = conn.execute(
            """
            SELECT
                xr.test_case_id,
                COALESCE(
                    tc.title,
                    'Unknown test case'
                ) AS test_case_title,

                COUNT(*) AS failure_count,

                SUM(CASE
                    WHEN xr.status = 'failed' THEN 1 ELSE 0
                END) AS failed_count,

                SUM(CASE
                    WHEN xr.status = 'timed_out' THEN 1 ELSE 0
                END) AS timed_out_count,

                SUM(CASE
                    WHEN xr.status = 'error' THEN 1 ELSE 0
                END) AS error_count,

                MAX(xr.created_at) AS last_failure_at

            FROM execution_results xr

            JOIN test_executions te
                ON te.id = xr.execution_id

            LEFT JOIN test_cases tc
                ON tc.id = xr.test_case_id

            WHERE te.project_id = ?
              AND xr.status IN ('failed', 'timed_out', 'error')
              AND date(COALESCE(te.started_at, te.created_at))
                  >= date('now', ?)

            GROUP BY xr.test_case_id, tc.title

            ORDER BY failure_count DESC, last_failure_at DESC

            LIMIT 10
            """,
            (project_id, date_modifier)
        ).fetchall()

        hotspots = [
            dict(row) for row in hotspot_rows
        ]

        # ------------------------------------------
        # 5. OVERALL PROJECT HEALTH INDICATORS
        # ------------------------------------------

        if total_criteria == 0:
            coverage_status = "not_assessed"
        elif approved_covered == total_criteria:
            coverage_status = "complete"
        elif approved_covered > 0:
            coverage_status = "partial"
        else:
            coverage_status = "not_covered"

        if review["total_test_cases"] == 0:
            review_status = "no_test_cases"
        elif (
            review["pending_test_cases"] > 0
            or review["rejected_test_cases"] > 0
            or review["other_test_cases"] > 0
        ):
            review_status = "review_required"
        else:
            review_status = "review_complete"

        if total_results == 0:
            execution_status = "no_execution_data"
        elif failure_count > 0:
            execution_status = "failures_detected"
        else:
            execution_status = "no_failures_detected"

        if (
            coverage_status == "not_assessed"
            or review_status == "no_test_cases"
            or execution_status == "no_execution_data"
        ):
            overall_status = "in_progress"

        elif (
            coverage_status != "complete"
            or review_status != "review_complete"
            or failure_count > 0
        ):
            overall_status = "needs_attention"

        else:
            overall_status = "healthy"

        health_indicators = [
            {
                "name": "Approved Requirement Coverage",
                "value": coverage["approved_coverage_percent"],
                "unit": "%",
                "status": coverage_status,
                "description": (
                    f"{approved_covered} of {total_criteria} "
                    "acceptance criteria have approved test coverage."
                )
            },
            {
                "name": "Test Case Approval",
                "value": review["approval_rate"],
                "unit": "%",
                "status": review_status,
                "description": (
                    f"{review['approved_test_cases']} approved, "
                    f"{review['pending_test_cases']} pending and "
                    f"{review['rejected_test_cases']} rejected."
                )
            },
            {
                "name": "Execution Success Rate",
                "value": execution["success_rate"],
                "unit": "%",
                "status": execution_status,
                "description": (
                    f"{execution['passed_count']} passed out of "
                    f"{total_results} recorded test results."
                )
            }
        ]

        return {
            "project_id": project_id,
            "project_name": project["name"],
            "application_url": project["application_url"],
            "environment": project["environment"],
            "report_period_days": days,

            "overall_status": overall_status,

            "generated_at": datetime.now(
                timezone.utc
            ).isoformat(timespec="seconds"),

            "requirement_coverage": coverage,
            "test_case_review": review,
            "execution_analytics": execution,
            "failure_hotspots": hotspots,
            "health_indicators": health_indicators,

            "methodology": {
                "approved_coverage": (
                    "An acceptance criterion counts as covered "
                    "when at least one linked test case is approved."
                ),
                "execution_failure": (
                    "Failed, timed-out and error results count "
                    "as execution failures."
                ),
                "overall_status": (
                    "Healthy requires complete approved criterion "
                    "coverage, completed test-case reviews, and "
                    "execution results without failures. Incomplete "
                    "assessment data is reported as in_progress."
                )
            },

            "message": "Consolidated QA health report generated successfully."
        }
@router.get("/health-report/pdf")
def download_qa_health_pdf(
    project_id: int,
    days: int = Query(default=30, ge=1, le=365)
):
    # Generate the same verified data used by the dashboard.
    report = get_project_health_report(
        project_id=project_id,
        days=days
    )

    # Include acceptance-criteria-level details.
    coverage_data = get_requirement_coverage(
        project_id=project_id
    )

    report["requirements"] = coverage_data["requirements"]

    pdf_bytes = build_qa_health_pdf(report)

    filename = f"qa-health-report-project-{project_id}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        }
    )