
import sqlite3

import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def client():
    return TestClient(main.app)


@pytest.fixture
def isolated_test_database(tmp_path, monkeypatch):
    db_path = tmp_path / "cross_framework_test.db"

    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE test_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project TEXT NOT NULL,
                run_id TEXT NOT NULL,
                framework TEXT NOT NULL,
                environment TEXT NOT NULL,
                total_tests INTEGER NOT NULL,
                total_duration_ms INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(project, run_id)
            )
        """)

        conn.execute("""
            CREATE TABLE test_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_db_id INTEGER NOT NULL,
                test_id TEXT NOT NULL,
                name TEXT NOT NULL,
                status TEXT NOT NULL,
                duration_ms INTEGER NOT NULL,
                retry_count INTEGER NOT NULL,
                failure_category TEXT,
                error_message TEXT,
                stack_trace TEXT,
                source_file TEXT,
                line_number INTEGER,
                column_number INTEGER,
                rtm_test_case_key TEXT,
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
    failure_category="assertion",
    status="failed"
):
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute("""
            INSERT INTO test_runs (
                project,
                run_id,
                framework,
                environment,
                total_tests,
                total_duration_ms
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            "Cross Framework Test Project",
            run_id,
            framework,
            "integration-test",
            1,
            100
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
            "CF-ASSERT-001",
            "Cross-framework assertion verification",
            status,
            100,
            0,
            failure_category,
            error_message,
            None
        ))


def test_same_failure_is_grouped_across_three_frameworks(
    client,
    isolated_test_database
):
    db_path = isolated_test_database

    insert_failure(
        db_path,
        "CF-SELENIUM-001",
        "selenium",
        "Assertion failed: expected: 2 received: 1"
    )

    insert_failure(
        db_path,
        "CF-PLAYWRIGHT-001",
        "playwright",
        " assertion FAILED: expected: 2 received: 1 "
    )

    insert_failure(
        db_path,
        "CF-API-001",
        "api",
        "Assertion failed: expected: 2 received: 1"
    )

    response = client.get("/api/failure-groups")

    assert response.status_code == 200

    data = response.json()

    assert data["total_failure_records"] == 3
    assert data["unique_failure_groups"] == 1
    assert data["duplicate_groups_count"] == 1

    group = data["duplicate_groups"][0]

    assert group["occurrence_count"] == 3
    assert group["failure_category"] == "assertion"

    assert set(group["frameworks"]) == {
    "Selenium",
    "Playwright",
    "API"
    }

    assert group["normalized_error"] == (
        "assertion failed: expected: 2 received: 1"
    )

    assert set(group["framework_fingerprints"].keys()) == {
    "selenium",
    "playwright",
    "api"
    }

    # Each framework must retain its own fingerprint.
    fingerprints = [
        group["framework_fingerprints"][framework][0]
        for framework in ("selenium", "playwright", "api")
    ]

    assert len(fingerprints) == 3
    assert len(set(fingerprints)) == 3

    assert len(group["runs"]) == 3

    assert {
        run["framework"] for run in group["runs"]
    } == {
        "Selenium",
        "Playwright",
        "API"
    }

    assert all(
        run["framework_fingerprint"]
        for run in group["runs"]
    )


def test_different_messages_and_categories_are_not_merged(
    client,
    isolated_test_database
):
    db_path = isolated_test_database

    insert_failure(
        db_path,
        "CF-DIFFERENT-001",
        "selenium",
        "Assertion failed: expected: 2 received: 1",
        "assertion"
    )

    insert_failure(
        db_path,
        "CF-DIFFERENT-002",
        "playwright",
        "Assertion failed: expected: 5 received: 4",
        "assertion"
    )

    insert_failure(
        db_path,
        "CF-DIFFERENT-003",
        "api",
        "Assertion failed: expected: 2 received: 1",
        "timeout"
    )

    response = client.get("/api/failure-groups")

    assert response.status_code == 200

    data = response.json()

    assert data["total_failure_records"] == 3
    assert data["unique_failure_groups"] == 3

    # Single-occurrence groups are not returned as duplicates.
    assert data["duplicate_groups_count"] == 0
    assert data["duplicate_groups"] == []


def test_missing_error_details_are_reported_as_incomplete(
    client,
    isolated_test_database
):
    insert_failure(
        isolated_test_database,
        "CF-INCOMPLETE-001",
        "playwright",
        None,
        failure_category="unknown"
    )

    response = client.get("/api/failure-groups")

    assert response.status_code == 200

    data = response.json()

    assert data["total_failure_records"] == 1
    assert data["unique_failure_groups"] == 0
    assert data["duplicate_groups"] == []

    assert data["incomplete_failures_count"] == 1

    incomplete = data["incomplete_failures"][0]

    assert incomplete["run_id"] == "CF-INCOMPLETE-001"
    assert incomplete["framework"] == "playwright"
    assert incomplete["reason"] == "Error details are missing"
