
import sqlite3

import pytest
from fastapi.testclient import TestClient

import main
from failure_fingerprint import (
    generate_cross_framework_fingerprint,
    generate_failure_fingerprint,
)


@pytest.fixture
def client():
    return TestClient(main.app)


@pytest.fixture
def isolated_test_database(tmp_path, monkeypatch):
    db_path = tmp_path / "root_cause_test.db"

    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE test_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project TEXT NOT NULL,
                run_id TEXT NOT NULL,
                framework TEXT NOT NULL,
                environment TEXT,
                total_tests INTEGER DEFAULT 1,
                total_duration_ms INTEGER DEFAULT 100,
                created_at TEXT NOT NULL,
                UNIQUE(project, run_id)
            )
        """)

        conn.execute("""
            CREATE TABLE test_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_db_id INTEGER NOT NULL,
                test_id TEXT,
                name TEXT,
                status TEXT NOT NULL,
                duration_ms INTEGER DEFAULT 100,
                retry_count INTEGER DEFAULT 0,
                failure_category TEXT,
                error_message TEXT,
                stack_trace TEXT,
                FOREIGN KEY(run_db_id) REFERENCES test_runs(id)
            )
        """)

    def test_connection():
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    monkeypatch.setattr(main, "get_connection", test_connection)

    return db_path


def insert_failure(
    db_path,
    run_id,
    framework,
    error_message,
    status="failed",
    project="Root Cause Demo",
    created_at="2026-11-12 10:00:00",
):
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute("""
            INSERT INTO test_runs (
                project,
                run_id,
                framework,
                environment,
                total_tests,
                total_duration_ms,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            project,
            run_id,
            framework,
            "integration-test",
            1,
            100,
            created_at,
        ))

        run_db_id = cursor.lastrowid

        conn.execute("""
            INSERT INTO test_results (
                run_db_id,
                test_id,
                name,
                status,
                duration_ms,
                retry_count,
                failure_category,
                error_message,
                stack_trace
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            run_db_id,
            "RC-ASSERT-001",
            "Verify expected and actual values",
            status,
            100,
            0,
            "assertion",
            error_message,
            None,
        ))


def test_same_root_cause_is_grouped_across_frameworks(
    client,
    isolated_test_database,
):
    db_path = isolated_test_database

    error = "Assertion failed: expected: 2 received: 1"

    insert_failure(
        db_path,
        "RC-SELENIUM-001",
        "selenium",
        error,
        created_at="2026-11-10 10:00:00",
    )

    insert_failure(
        db_path,
        "RC-PLAYWRIGHT-001",
        "playwright",
        " assertion FAILED: expected: 2 received: 1 ",
        created_at="2026-11-11 10:00:00",
    )

    insert_failure(
        db_path,
        "RC-API-001",
        "api",
        error,
        created_at="2026-11-12 10:00:00",
    )

    response = client.get("/api/root-cause-intelligence")

    assert response.status_code == 200

    data = response.json()

    assert data["total_failures_analyzed"] == 3
    assert data["analyzed_failure_groups"] == 1

    group = data["root_cause_groups"][0]

    assert group["occurrence_count"] == 3
    assert group["failure_category"] == "assertion"
    assert group["recurring"] is True

    assert {
        run["framework"] for run in group["runs"]
    } == {
        "Selenium",
        "Playwright",
        "API",
    }

    expected_fingerprint = generate_cross_framework_fingerprint(
        failure_category="assertion",
        error_message=error,
    )

    assert group["fingerprint"] == expected_fingerprint["fingerprint"]

    assert group["normalized_error"] == (
        "assertion failed: expected: 2 received: 1"
    )

    # Preserve each framework's original fingerprint.
    assert set(group["framework_fingerprints"].keys()) == {
        "selenium",
        "playwright",
        "api",
    }

    framework_fingerprints = [
        group["framework_fingerprints"][framework][0]
        for framework in ("selenium", "playwright", "api")
    ]

    assert len(set(framework_fingerprints)) == 3

    # Preserve framework identity in execution history.
    assert len(group["runs"]) == 3

    assert {
    run["framework"] for run in group["runs"]
    } == {
        "Selenium",
        "Playwright",
        "API",
    }

    assert all(
        run["framework_fingerprint"]
        for run in group["runs"]
    )

    assert group["first_seen"] == "2026-11-10 10:00:00"
    assert group["last_seen"] == "2026-11-12 10:00:00"


def test_different_failures_are_not_merged(
    client,
    isolated_test_database,
):
    db_path = isolated_test_database

    insert_failure(
        db_path,
        "RC-DIFF-001",
        "selenium",
        "Assertion failed: expected: 2 received: 1",
    )

    insert_failure(
        db_path,
        "RC-DIFF-002",
        "playwright",
        "Assertion failed: expected: 5 received: 4",
    )

    insert_failure(
        db_path,
        "RC-DIFF-003",
        "api",
        "Connection timed out while calling endpoint",
    )

    response = client.get("/api/root-cause-intelligence")

    assert response.status_code == 200

    data = response.json()

    assert data["total_failures_analyzed"] == 3
    assert data["analyzed_failure_groups"] == 3


def test_framework_filter_returns_only_selected_framework(
    client,
    isolated_test_database,
):
    db_path = isolated_test_database

    error = "Assertion failed: expected: 2 received: 1"

    insert_failure(
        db_path,
        "RC-FILTER-SELENIUM",
        "selenium",
        error,
    )

    insert_failure(
        db_path,
        "RC-FILTER-PLAYWRIGHT",
        "playwright",
        error,
    )

    response = client.get(
        "/api/root-cause-intelligence",
        params={"framework": "PLAYWRIGHT"},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total_failures_analyzed"] == 1
    assert data["analyzed_failure_groups"] == 1

    group = data["root_cause_groups"][0]

    assert group["frameworks"] == ["Playwright"]
    assert group["occurrence_count"] == 1


def test_project_filter_returns_only_selected_project(
    client,
    isolated_test_database,
):
    db_path = isolated_test_database

    error = "Assertion failed: expected: 2 received: 1"

    insert_failure(
        db_path,
        "RC-PROJECT-001",
        "selenium",
        error,
        project="Project A",
    )

    insert_failure(
        db_path,
        "RC-PROJECT-002",
        "playwright",
        error,
        project="Project B",
    )

    response = client.get(
        "/api/root-cause-intelligence",
        params={"project": "Project A"},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total_failures_analyzed"] == 1

    group = data["root_cause_groups"][0]

    assert group["projects"] == ["Project A"]
    assert group["frameworks"] == ["Selenium"]


def test_missing_error_details_are_counted_as_incomplete(
    client,
    isolated_test_database,
):
    insert_failure(
        isolated_test_database,
        "RC-INCOMPLETE-001",
        "playwright",
        None,
    )

    response = client.get("/api/root-cause-intelligence")

    assert response.status_code == 200

    data = response.json()

    assert data["total_failures_analyzed"] == 1
    assert data["incomplete_failures"] == 1
    assert data["analyzed_failure_groups"] == 0
    assert data["root_cause_groups"] == []
