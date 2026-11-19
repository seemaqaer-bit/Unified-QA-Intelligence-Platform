import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.main import app
import backend.routers.dom_discovery as dom_discovery_router


@pytest.fixture
def api_setup(monkeypatch, tmp_path):
    db_path = tmp_path / "dom_discovery_api.db"

    conn = sqlite3.connect(db_path)

    conn.executescript("""
        CREATE TABLE projects (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            application_url TEXT,
            environment TEXT
        );

        CREATE TABLE project_test_authorizations (
            id INTEGER PRIMARY KEY,
            project_id INTEGER NOT NULL,
            application_url TEXT NOT NULL,
            environment TEXT NOT NULL,
            authorized_by TEXT NOT NULL,
            authorization_scope TEXT NOT NULL,
            status TEXT NOT NULL,
            expires_at TEXT
        );

        CREATE TABLE test_executions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL
        );

        CREATE TABLE execution_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id INTEGER NOT NULL,
            test_case_id INTEGER,
            status TEXT
        );

        INSERT INTO projects (
            id, name, application_url, environment
        )
        VALUES (
            1, 'DOM Discovery Test',
            'https://qa.example.net', 'staging'
        );

        INSERT INTO project_test_authorizations (
            id, project_id, application_url, environment,
            authorized_by, authorization_scope, status, expires_at
        )
        VALUES (
            100, 1, 'https://qa.example.net', 'staging',
            'QA Admin', 'Authorized DOM inspection',
            'active', NULL
        );
    """)

    conn.execute("""
        CREATE TABLE project_authorization_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            authorization_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            actor TEXT NOT NULL,
            comment TEXT
        )
    """)

    conn.commit()
    conn.close()

    def test_connection():
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    monkeypatch.setattr(
        dom_discovery_router,
        "get_connection",
        test_connection,
    )

    return test_connection


def test_authorized_project_runs_dom_discovery(
    api_setup,
    monkeypatch,
):
    calls = []

    def fake_supervisor(application_url, timeout_ms):
        calls.append((application_url, timeout_ms))

        return {
            "status": "success",
            "application_url": application_url,
            "page_title": "QA Login",
            "total_discovered": 3,
            "verified_count": 2,
            "unresolved_count": 1,
            "elements": [],
            "duration_ms": 500,
            "message": "Discovery completed.",
        }

    monkeypatch.setattr(
        dom_discovery_router,
        "execute_dom_discovery_supervised",
        fake_supervisor,
    )

    client = TestClient(app)

    response = client.post(
        "/api/projects/1/dom-discovery",
        json={"timeout_ms": 10000},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert len(calls) == 1
    assert calls[0] == ("https://qa.example.net", 10000)

    conn = api_setup()
    assert conn.execute(
        "SELECT COUNT(*) FROM test_executions"
    ).fetchone()[0] == 0
    assert conn.execute(
        "SELECT COUNT(*) FROM execution_results"
    ).fetchone()[0] == 0
    conn.close()


def test_missing_project_returns_404(
    api_setup,
    monkeypatch,
):
    def unexpected_supervisor(*args, **kwargs):
        pytest.fail("Supervisor must not run for a missing project.")

    monkeypatch.setattr(
        dom_discovery_router,
        "execute_dom_discovery_supervised",
        unexpected_supervisor,
    )

    response = TestClient(app).post(
        "/api/projects/999/dom-discovery",
        json={},
    )

    assert response.status_code == 404


def test_missing_authorization_returns_403(
    api_setup,
    monkeypatch,
):
    conn = api_setup()
    conn.execute("DELETE FROM project_test_authorizations")
    conn.commit()
    conn.close()

    def unexpected_supervisor(*args, **kwargs):
        pytest.fail("Supervisor must not run without authorization.")

    monkeypatch.setattr(
        dom_discovery_router,
        "execute_dom_discovery_supervised",
        unexpected_supervisor,
    )

    response = TestClient(app).post(
        "/api/projects/1/dom-discovery",
        json={},
    )

    assert response.status_code == 403


def test_discovery_timeout_returns_504(
    api_setup,
    monkeypatch,
):
    def fake_supervisor(application_url, timeout_ms):
        return {
            "status": "timed_out",
            "error_message": "Discovery timed out.",
            "duration_ms": timeout_ms,
            "elements": [],
        }

    monkeypatch.setattr(
        dom_discovery_router,
        "execute_dom_discovery_supervised",
        fake_supervisor,
    )

    response = TestClient(app).post(
        "/api/projects/1/dom-discovery",
        json={},
    )

    assert response.status_code == 504


def test_expired_authorization_returns_403(
    api_setup,
    monkeypatch,
):
    conn = api_setup()
    conn.execute(
        """
        UPDATE project_test_authorizations
        SET expires_at = ?
        WHERE id = 100
        """,
        ("2000-01-01T00:00:00+00:00",),
    )
    conn.commit()
    conn.close()

    def unexpected_supervisor(*args, **kwargs):
        pytest.fail("Supervisor must not run with expired authorization.")

    monkeypatch.setattr(
        dom_discovery_router,
        "execute_dom_discovery_supervised",
        unexpected_supervisor,
    )

    response = TestClient(app).post(
        "/api/projects/1/dom-discovery",
        json={},
    )

    assert response.status_code == 403


def test_supervisor_error_returns_500(
    api_setup,
    monkeypatch,
):
    def fake_supervisor(application_url, timeout_ms):
        return {
            "status": "error",
            "error_message": "Internal discovery failure.",
            "duration_ms": 100,
            "elements": [],
        }

    monkeypatch.setattr(
        dom_discovery_router,
        "execute_dom_discovery_supervised",
        fake_supervisor,
    )

    response = TestClient(app).post(
        "/api/projects/1/dom-discovery",
        json={},
    )

    assert response.status_code == 500

