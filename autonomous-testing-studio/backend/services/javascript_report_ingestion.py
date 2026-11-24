
import os
import hashlib
import shutil
import uuid

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from backend.database import get_connection
from backend.reports.playwright_json_parser import (
    parse_playwright_report,
    validate_javascript_report,
)
from backend.services.javascript_scripts import calculate_script_hash


BASE_DIR = Path(__file__).resolve().parent.parent

ARTIFACTS_DIR = Path(os.environ.get("ATS_ARTIFACTS_DIR") or (BASE_DIR / "execution" / "artifacts")).expanduser().resolve() / "javascript-imports"

MAX_REPORT_SIZE_BYTES = 10 * 1024 * 1024


def calculate_file_hash(file_path):
    """Calculate SHA-256 for a report file."""

    sha256 = hashlib.sha256()

    with Path(file_path).open("rb") as file:
        for chunk in iter(lambda: file.read(65536), b""):
            sha256.update(chunk)

    return sha256.hexdigest()


def validate_project_url(application_url, environment):
    """Validate the project environment and application URL."""

    if environment not in ("test", "staging"):
        raise ValueError(
            "Report ingestion is allowed only for test or staging projects."
        )

    parsed = urlparse(application_url or "")

    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("Project application URL is invalid.")


def validate_authorization(conn, project):
    """Find an active, unexpired authorization for this project."""

    rows = conn.execute(
        """
        SELECT *
        FROM project_test_authorizations
        WHERE project_id = ?
          AND application_url = ?
          AND environment = ?
          AND status = 'active'
        ORDER BY id DESC
        """,
        (
            project["id"],
            project["application_url"],
            project["environment"],
        ),
    ).fetchall()

    now = datetime.now(timezone.utc)

    for authorization in rows:
        expiry = authorization["expires_at"]

        if expiry:
            try:
                expires_at = datetime.fromisoformat(expiry)

                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(
                        tzinfo=timezone.utc
                    )

            except ValueError:
                expires_at = now

            if now >= expires_at:
                conn.execute(
                    """
                    UPDATE project_test_authorizations
                    SET status = 'expired'
                    WHERE id = ? AND status = 'active'
                    """,
                    (authorization["id"],),
                )

                conn.execute(
                    """
                    INSERT INTO project_authorization_events (
                        authorization_id,
                        event_type,
                        actor,
                        comment
                    )
                    VALUES (?, 'expired', 'system', ?)
                    """,
                    (
                        authorization["id"],
                        "Authorization expired before report ingestion.",
                    ),
                )

                continue

        return authorization

    return None

def validate_report_test_mapping(result, test_case):
    """Ensure the imported report belongs to the expected test case."""

    report_title = " ".join(
        result["test_title"].split()
    ).casefold()

    expected_title = " ".join(
        test_case["title"].split()
    ).casefold()

    if report_title != expected_title:
        raise ValueError(
            "Report test title does not match the approved test case. "
            f"Expected: {test_case['title']}; "
            f"Received: {result['test_title']}."
        )

    return True

def import_javascript_report(
    project_id,
    test_case_id,
    script_id,
    script_version,
    report_source_path,
):
    """
    Import an externally generated Playwright JSON report.

    This function does NOT execute JavaScript.

    It validates authorization, requirement approval,
    test-case approval, script approval, script integrity,
    report structure, and exact test-title mapping.

    Database records are committed together.
    """

    source_path = Path(report_source_path)

    if not source_path.is_file():
        raise FileNotFoundError("Report file was not found.")

    if source_path.stat().st_size > MAX_REPORT_SIZE_BYTES:
        raise ValueError("Report exceeds the 10 MB size limit.")

    parsed_report = parse_playwright_report(source_path)

    result = validate_javascript_report(parsed_report)

    conn = get_connection()

    stored_report_path = None

    try:
        conn.execute("BEGIN IMMEDIATE")

        # -----------------------------------------
        # 1. Validate project
        # -----------------------------------------

        project = conn.execute(
            """
            SELECT id, name, application_url, environment
            FROM projects
            WHERE id = ?
            """,
            (project_id,),
        ).fetchone()

        if project is None:
            raise ValueError("Project not found.")

        validate_project_url(
            project["application_url"],
            project["environment"],
        )

        # -----------------------------------------
        # 2. Validate project authorization
        # -----------------------------------------

        authorization = validate_authorization(
            conn,
            project,
        )

        if authorization is None:
            conn.commit()

            raise ValueError(
                "An active, unexpired project authorization "
                "matching the application URL and environment is required."
            )

        # -----------------------------------------
        # 3. Validate test case and requirement
        # -----------------------------------------

        test_case = conn.execute(
            """
            SELECT
                tc.id,
                tc.project_id,
                tc.title,
                tc.requirement_id,
                tc.review_status,
                er.review_status AS requirement_review_status
            FROM test_cases tc
            LEFT JOIN extracted_requirements er
                ON er.id = tc.requirement_id
            WHERE tc.id = ?
              AND tc.project_id = ?
            """,
            (test_case_id, project_id),
        ).fetchone()

        if test_case is None:
            raise ValueError(
                "Test case does not belong to the specified project."
            )

        if test_case["review_status"] != "approved":
            raise ValueError("Test case is not approved.")

        if test_case["requirement_id"] is None:
            raise ValueError("Test case has no parent requirement.")

        if test_case["requirement_review_status"] != "approved":
            raise ValueError("Parent requirement is not approved.")

        # -----------------------------------------
        # 4. Validate exact script version
        # -----------------------------------------

        script = conn.execute(
            """
            SELECT *
            FROM javascript_test_scripts
            WHERE id = ?
              AND project_id = ?
              AND test_case_id = ?
              AND version = ?
            """,
            (
                script_id,
                project_id,
                test_case_id,
                script_version,
            ),
        ).fetchone()

        if script is None:
            raise ValueError(
                "The specified JavaScript script version was not found."
            )

        if script["review_status"] != "approved":
            raise ValueError("JavaScript script is not approved.")

        actual_script_hash = calculate_script_hash(
            script["script_content"]
        )

        if actual_script_hash != script["content_sha256"]:
            raise ValueError(
                "JavaScript script integrity verification failed."
            )

        # -----------------------------------------
        # 5. Validate exact report-to-test mapping
        # -----------------------------------------

        validate_report_test_mapping(
            result,
            test_case
        )

        # -----------------------------------------
        # 6. Store report in managed artifact folder
        # -----------------------------------------

        ARTIFACTS_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )

        report_filename = (
            f"project-{project_id}_"
            f"execution-{uuid.uuid4().hex}.json"
        )

        stored_report_path = (
            ARTIFACTS_DIR / report_filename
        )

        shutil.copyfile(
            source_path,
            stored_report_path,
        )

        report_hash = calculate_file_hash(
            stored_report_path
        )

        # -----------------------------------------
        # 7. Create imported execution record
        # -----------------------------------------

        imported_at = datetime.now(
            timezone.utc
        ).isoformat(timespec="seconds")

        execution_name = (
            "IMPORTED PLAYWRIGHT JSON REPORT - "
            f"{test_case['title']}"
        )

        cursor = conn.execute(
            """
            INSERT INTO test_executions (
                project_id,
                execution_name,
                application_url,
                status,
                started_at,
                completed_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                execution_name,
                project["application_url"],
                result["status"],
                imported_at,
                imported_at,
            ),
        )

        execution_id = cursor.lastrowid

        # -----------------------------------------
        # 8. Store normalized test result
        # -----------------------------------------

        conn.execute(
            """
            INSERT INTO execution_results (
                execution_id,
                test_case_id,
                status,
                error_message,
                duration_ms
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                execution_id,
                test_case_id,
                result["status"],
                result.get("error_message"),
                result.get("duration_ms", 0),
            ),
        )

        # -----------------------------------------
        # 9. Store JavaScript execution metadata
        # -----------------------------------------

        
        conn.execute(
            """
            INSERT INTO javascript_execution_metadata (
                execution_id,
                script_id,
                script_version,
                report_path,
                report_sha256,
                engine,
                retry_count,
                attempt_count,
                flaky
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                execution_id,
                script_id,
                script_version,
                str(stored_report_path),
                report_hash,
                "playwright-javascript",
                int(result.get("retry_count", 0) or 0),
                int(result.get("attempt_count", 1) or 1),
                int(bool(result.get("flaky", False))),
            ),
        )


        # -----------------------------------------
        # 10. Commit all database records together
        # -----------------------------------------

        conn.commit()

        return {
            "project_id": project_id,
            "execution_id": execution_id,
            "test_case_id": test_case_id,
            "script_id": script_id,
            "script_version": script_version,
            "authorization_id": authorization["id"],
            "status": result["status"],
            "duration_ms": result.get("duration_ms", 0),
            "retry_count": result.get("retry_count", 0),
            "flaky": result.get("flaky", False),
            "report_source": "imported",
            "report_sha256": report_hash,
            "message": (
                "External Playwright report imported successfully. "
                "No JavaScript execution was performed by this platform."
            ),
        }

    except Exception:
        conn.rollback()

        if stored_report_path and stored_report_path.exists():
            stored_report_path.unlink()

        raise

    finally:
        conn.close()

