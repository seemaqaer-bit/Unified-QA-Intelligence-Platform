import sqlite3

import pytest
from fastapi.testclient import TestClient

import backend.database as database
import backend.main as main
import backend.auth.rate_limit as rate_limit
from backend.auth.config import AUTH_SETTINGS
from backend.auth.password import hash_password


@pytest.fixture
def api_client(monkeypatch, tmp_path):
    db_path = tmp_path / "execution_history_test.db"
    monkeypatch.setattr(database, "DB_PATH", db_path)

    import backend.migrate_requirement_reviews as requirement_reviews
    import backend.migrate_test_case_reviews as test_case_reviews
    import backend.migrate_test_case_review_history as review_history
    import backend.migrate_test_case_traceability as traceability
    import backend.migrate_javascript_scripts as javascript_scripts
    import backend.migrate_javascript_execution_metadata as javascript_metadata

    for module in (
        requirement_reviews,
        test_case_reviews,
        review_history,
        traceability,
        javascript_scripts,
        javascript_metadata,
    ):
        monkeypatch.setattr(module, "DB_PATH", db_path)

    monkeypatch.setattr(
        javascript_metadata,
        "BACKUP_PATH",
        tmp_path / "javascript_metadata_backup.db",
    )

    monkeypatch.setattr(
        rate_limit,
        "_get_secret",
        lambda: b"test-only-login-rate-limit-secret-123456",
    )

    with TestClient(main.app) as client:
        password = "StrongTestPassword!123"

        with sqlite3.connect(db_path) as conn:
            conn.execute(
                """
                INSERT INTO users (
                    email,
                    password_hash,
                    display_name,
                    is_active,
                    is_platform_admin
                )
                VALUES (?, ?, ?, 1, 1)
                """,
                (
                    "history-admin@example.com",
                    hash_password(password),
                    "Execution History Admin",
                ),
            )
            conn.commit()

        login_response = client.post(
            "/api/auth/login",
            json={
                "email": "history-admin@example.com",
                "password": password,
            },
        )
        assert login_response.status_code == 200, login_response.text

        csrf_token = login_response.json()["csrf_token"]
        client.headers.update({
            AUTH_SETTINGS.csrf_header_name: csrf_token,
        })

        yield client, db_path


def create_project(client, name="Execution History Project"):
    response = client.post(
        "/api/projects/",
        json={
            "name": name,
            "application_url": "https://qa.example.net",
            "environment": "test",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def insert_test_case(db_path, project_id, test_case_id=1):
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO test_cases (
                id, project_id, title, test_type, priority
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                test_case_id,
                project_id,
                "Verify login page",
                "positive",
                "high",
            ),
        )


def insert_execution(
    db_path,
    project_id,
    name="Regression execution",
    status="passed",
    created_at="2026-11-19 10:00:00",
):
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO test_executions (
                project_id,
                execution_name,
                application_url,
                status,
                started_at,
                completed_at,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                name,
                "https://qa.example.net",
                status,
                created_at,
                created_at,
                created_at,
            ),
        )
        return cursor.lastrowid


def insert_result(
    db_path,
    execution_id,
    test_case_id=None,
    status="passed",
    error_message=None,
    duration_ms=100,
    screenshot_path=None,
    trace_path=None,
):
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO execution_results (
                execution_id,
                test_case_id,
                status,
                error_message,
                duration_ms,
                screenshot_path,
                trace_path
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                execution_id,
                test_case_id,
                status,
                error_message,
                duration_ms,
                screenshot_path,
                trace_path,
            ),
        )
        return cursor.lastrowid


def insert_imported_metadata(db_path, execution_id):
    with sqlite3.connect(db_path) as conn:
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
                20,
                2,
                "artifacts/report.json",
                "a" * 64,
                "playwright-javascript",
                1,
                2,
                1,
            ),
        )


def history_url(project_id):
    return f"/api/projects/{project_id}/executions/"


def test_execution_history_returns_empty_list(api_client):
    client, _ = api_client
    project = create_project(client)

    response = client.get(history_url(project["id"]))

    assert response.status_code == 200
    result = response.json()

    assert result["project_id"] == project["id"]
    assert result["project_name"] == project["name"]
    assert result["total_executions"] == 0
    assert result["executions"] == []


def test_execution_history_returns_404_for_missing_project(api_client):
    client, _ = api_client

    response = client.get(history_url(999999))

    assert response.status_code == 404


def test_execution_history_supports_limit_and_offset(api_client):
    client, db_path = api_client
    project = create_project(client)

    first_id = insert_execution(
        db_path, project["id"], "Oldest", created_at="2026-11-19 08:00:00"
    )
    second_id = insert_execution(
        db_path, project["id"], "Middle", created_at="2026-11-19 09:00:00"
    )
    third_id = insert_execution(
        db_path, project["id"], "Newest", created_at="2026-11-19 10:00:00"
    )

    response = client.get(
        history_url(project["id"]),
        params={"limit": 1, "offset": 1},
    )

    assert response.status_code == 200
    result = response.json()

    assert result["total_executions"] == 3
    assert result["limit"] == 1
    assert result["offset"] == 1
    assert len(result["executions"]) == 1
    assert result["executions"][0]["execution_id"] == second_id

    assert first_id != second_id != third_id


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
    ],
)
def test_execution_history_rejects_invalid_pagination(api_client, params):
    client, _ = api_client
    project = create_project(client)

    response = client.get(
        history_url(project["id"]),
        params=params,
    )

    assert response.status_code == 422


def test_execution_history_aggregates_results_and_import_metadata(api_client):
    client, db_path = api_client
    project = create_project(client)

    execution_id = insert_execution(
        db_path,
        project["id"],
        name="Imported Playwright report",
    )

    insert_result(db_path, execution_id, status="passed")
    insert_result(db_path, execution_id, status="failed")
    insert_result(db_path, execution_id, status="timed_out")
    insert_result(db_path, execution_id, status="error")
    insert_result(db_path, execution_id, status="skipped")

    insert_imported_metadata(db_path, execution_id)

    response = client.get(history_url(project["id"]))

    assert response.status_code == 200
    result = response.json()

    assert result["total_executions"] == 1
    item = result["executions"][0]

    assert item["execution_id"] == execution_id
    assert item["total_test_cases"] == 5
    assert item["passed_count"] == 1
    assert item["failed_count"] == 1
    assert item["timed_out_count"] == 1
    assert item["error_count"] == 1
    assert item["skipped_count"] == 1

    assert item["execution_engine"] == "playwright-javascript"
    assert item["execution_source"] == "imported_report"
    assert item["javascript_script_id"] == 20
    assert item["javascript_script_version"] == 2
    assert item["imported_report_sha256"] == "a" * 64
    assert item["retry_count"] == 1
    assert item["attempt_count"] == 2
    assert item["flaky"] is True


def test_execution_history_native_execution_uses_default_metadata(api_client):
    client, db_path = api_client
    project = create_project(client)

    execution_id = insert_execution(db_path, project["id"])

    response = client.get(history_url(project["id"]))

    assert response.status_code == 200
    item = response.json()["executions"][0]

    assert item["execution_id"] == execution_id
    assert item["execution_engine"] == "python-playwright"
    assert item["execution_source"] == "native_execution"
    assert item["javascript_script_id"] is None
    assert item["retry_count"] == 0
    assert item["attempt_count"] == 1
    assert item["flaky"] is False
    assert item["total_test_cases"] == 0


def test_execution_details_returns_result_information(api_client):
    client, db_path = api_client
    project = create_project(client)

    insert_test_case(db_path, project["id"], test_case_id=10)

    execution_id = insert_execution(db_path, project["id"])

    insert_result(
        db_path,
        execution_id,
        test_case_id=10,
        status="failed",
        error_message="Expected heading was not visible.",
        duration_ms=321,
        screenshot_path="artifacts/failure.png",
        trace_path="artifacts/failure.zip",
    )

    response = client.get(
        f"/api/projects/{project['id']}/executions/{execution_id}"
    )

    assert response.status_code == 200
    result = response.json()

    assert result["execution"]["execution_id"] == execution_id
    assert result["execution"]["execution_source"] == "native_execution"
    assert result["execution"]["flaky"] is False
    assert result["result_count"] == 1

    detail = result["results"][0]

    assert detail["test_case_id"] == 10
    assert detail["test_case_title"] == "Verify login page"
    assert detail["test_type"] == "positive"
    assert detail["priority"] == "high"
    assert detail["status"] == "failed"
    assert detail["error_message"] == "Expected heading was not visible."
    assert detail["duration_ms"] == 321
    assert detail["screenshot_available"] == 1
    assert detail["trace_available"] == 1


def test_execution_details_are_scoped_to_project(api_client):
    client, db_path = api_client

    project_one = create_project(client, "Project One")
    project_two = create_project(client, "Project Two")

    execution_id = insert_execution(db_path, project_one["id"])

    response = client.get(
        f"/api/projects/{project_two['id']}/executions/{execution_id}"
    )

    assert response.status_code == 404


def test_execution_details_returns_404_for_missing_execution(api_client):
    client, _ = api_client
    project = create_project(client)

    response = client.get(
        f"/api/projects/{project['id']}/executions/999999"
    )

    assert response.status_code == 404
