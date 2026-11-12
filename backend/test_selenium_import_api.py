import sqlite3
import pytest
from fastapi.testclient import TestClient

import test_runs_api
from main import app


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def isolated_test_database(tmp_path, monkeypatch):
    db_path = tmp_path / "selenium_test.db"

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

    monkeypatch.setattr(
        test_runs_api,
        "get_connection",
        test_connection
    )

    return db_path


VALID_TESTNG_REPORT = """<?xml version="1.0" encoding="UTF-8"?>
<testng-results retried="1" ignored="1" total="3" passed="1" failed="0" skipped="0">
    <suite name="SeleniumSuite">
        <test name="API Tests">
            <class name="com.orangehrm.test.ApiTest">
                <test-method
                    name="verifyGetUserAPI"
                    signature="verifyGetUserAPI()"
                    duration-ms="2226"
                    status="PASS"/>

                <test-method
                    retried="true"
                    name="verifyRetryProbe"
                    signature="verifyRetryProbe()[pri:0, instance:com.orangehrm.test.ApiRetryProbeTest@f5ac9e4]"
                    duration-ms="12"
                    status="SKIP">
                    <exception class="java.lang.AssertionError">
                        <message><![CDATA[Intentional first-attempt failure]]></message>
                        <full-stacktrace><![CDATA[
java.lang.AssertionError: Intentional first-attempt failure
at com.orangehrm.test.ApiRetryProbeTest.verifyRetryProbe(ApiRetryProbeTest.java:15)
                        ]]></full-stacktrace>
                    </exception>
                </test-method>

                <test-method
                    name="verifyRetryProbe"
                    signature="verifyRetryProbe()[pri:0, instance:com.orangehrm.test.ApiRetryProbeTest@f5ac9e4]"
                    duration-ms="1"
                    status="PASS"/>
            </class>
        </test>
    </suite>
</testng-results>
"""


def make_payload(
    report=VALID_TESTNG_REPORT,
    run_id="SEL-API-TEST-001"
):
    return {
        "project": "Selenium API Test Project",
        "run_id": run_id,
        "environment": "QA",
        "report_format": "xml",
        "report": report
    }


def test_import_selenium_invalid_xml_returns_400(client):
    response = client.post(
        "/api/test-runs/import/selenium",
        json=make_payload("<testng-results>")
    )

    assert response.status_code == 400
    assert "Invalid TestNG XML" in response.json()["detail"]


def test_import_selenium_valid_report(client, monkeypatch):
    captured = {}

    def mock_ingest_test_run(run):
        captured["run"] = run

        return {
            "message": "TestNG report imported successfully",
            "run_id": run.run_id,
            "framework": run.framework,
            "total_tests": len(run.tests)
        }

    monkeypatch.setattr(
        test_runs_api,
        "ingest_test_run",
        mock_ingest_test_run
    )

    response = client.post(
        "/api/test-runs/import/selenium",
        json=make_payload()
    )

    assert response.status_code == 200

    data = response.json()

    assert data["run_id"] == "SEL-API-TEST-001"
    assert data["framework"] == "selenium"
    assert data["total_tests"] == 2

    normalized_run = captured["run"]

    assert [test.status for test in normalized_run.tests] == [
        "passed",
        "flaky"
    ]
    assert normalized_run.tests[1].retry_count == 1


def test_import_selenium_persists_run_and_results(
    client,
    isolated_test_database
):
    response = client.post(
        "/api/test-runs/import/selenium",
        json=make_payload(run_id="SEL-PERSIST-001")
    )

    assert response.status_code == 200

    data = response.json()

    assert data["framework"] == "selenium"
    assert data["total_tests"] == 2
    assert data["total_duration_ms"] == 2239
    assert data["results"]["passed"] == 1
    assert data["results"]["flaky"] == 1

    with sqlite3.connect(isolated_test_database) as conn:
        run = conn.execute("""
            SELECT project, run_id, framework, environment,
                   total_tests, total_duration_ms
            FROM test_runs
            WHERE run_id = ?
        """, ("SEL-PERSIST-001",)).fetchone()

        result = conn.execute("""
            SELECT test_id, status, duration_ms, retry_count,
                   failure_category, error_message,
                   source_file, line_number
            FROM test_results
            WHERE run_db_id = (
                SELECT id FROM test_runs WHERE run_id = ?
            )
            ORDER BY id
        """, ("SEL-PERSIST-001",)).fetchall()

    assert run == (
        "Selenium API Test Project",
        "SEL-PERSIST-001",
        "selenium",
        "QA",
        2,
        2239
    )

    assert len(result) == 2

    flaky = result[1]

    assert flaky[1] == "flaky"
    assert flaky[2] == 13
    assert flaky[3] == 1
    assert flaky[4] == "assertion"
    assert flaky[5] == "Intentional first-attempt failure"
    assert flaky[6] == "ApiRetryProbeTest.java"
    assert flaky[7] == 15


def test_duplicate_selenium_import_returns_409(
    client,
    isolated_test_database
):
    payload = make_payload(run_id="SEL-DUPLICATE-001")

    first_response = client.post(
        "/api/test-runs/import/selenium",
        json=payload
    )

    assert first_response.status_code == 200

    second_response = client.post(
        "/api/test-runs/import/selenium",
        json=payload
    )

    assert second_response.status_code == 409
    assert second_response.json()["detail"] == (
        "This run_id already exists for this project."
    )

    with sqlite3.connect(isolated_test_database) as conn:
        run_count = conn.execute(
            "SELECT COUNT(*) FROM test_runs"
        ).fetchone()[0]

        result_count = conn.execute(
            "SELECT COUNT(*) FROM test_results"
        ).fetchone()[0]

    assert run_count == 1
    assert result_count == 2
