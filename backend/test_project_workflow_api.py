
import sqlite3

import pytest
from fastapi.testclient import TestClient

import database
import main
import project_registry as registry
import project_workflow as workflow


@pytest.fixture
def isolated_workflow_database(tmp_path, monkeypatch):
    db_path = tmp_path / "workflow_api_test.db"

    def test_connection():
        conn = sqlite3.connect(
            db_path,
            timeout=10.0,
            factory=database.ClosingConnection
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 10000")
        return conn

    # Patch both modules because they imported get_connection directly.
    monkeypatch.setattr(
        registry,
        "get_connection",
        test_connection
    )

    monkeypatch.setattr(
        workflow,
        "get_connection",
        test_connection
    )

    # Initialize all required tables in the temporary database.
    registry.initialize_project_registry()
    workflow.initialize_workflow_tables()

    return db_path


@pytest.fixture
def client(isolated_workflow_database):
    return TestClient(main.app)


def mock_successful_execution(monkeypatch):
    monkeypatch.setattr(
        workflow,
        "scan_project",
        lambda path: {
            "scanned_file_count": 5,
            "warnings": [],
            "files": ["main.py", "requirements.txt"]
        }
    )

    monkeypatch.setattr(
        workflow,
        "understand_project",
        lambda path, scan_report: {
            "project_type": "Python",
            "frameworks": ["FastAPI"],
            "summary": "API test project"
        }
    )


def create_workflow_request(client, project_path):
    return client.post(
        "/api/project-workflows",
        json={
            "project_path": str(project_path),
            "metadata": {
                "source": "api-test"
            }
        }
    )


def test_create_workflow_api(client, tmp_path):
    project_path = tmp_path / "api_project"
    project_path.mkdir()

    response = create_workflow_request(
        client,
        project_path
    )

    assert response.status_code == 201

    data = response.json()

    assert data["message"] == (
        "Project workflow created successfully."
    )

    result = data["workflow"]

    assert result["status"] == "pending"
    assert result["metadata"] == {
        "source": "api-test"
    }

    assert [
        step["step_name"] for step in result["steps"]
    ] == [
        "registration",
        "scanning",
        "understanding"
    ]


def test_get_workflow_and_steps_api(client, tmp_path):
    project_path = tmp_path / "get_project"
    project_path.mkdir()

    created = create_workflow_request(
        client,
        project_path
    )

    workflow_id = created.json()["workflow"]["id"]

    response = client.get(
        f"/api/project-workflows/{workflow_id}"
    )

    assert response.status_code == 200

    result = response.json()

    assert result["id"] == workflow_id
    assert result["status"] == "pending"

    steps_response = client.get(
        f"/api/project-workflows/{workflow_id}/steps"
    )

    assert steps_response.status_code == 200

    steps_data = steps_response.json()

    assert steps_data["workflow_id"] == workflow_id
    assert len(steps_data["steps"]) == 3

    assert all(
        step["status"] == "pending"
        for step in steps_data["steps"]
    )


def test_start_workflow_api(client, monkeypatch, tmp_path):
    project_path = tmp_path / "start_project"
    project_path.mkdir()

    mock_successful_execution(monkeypatch)

    created = create_workflow_request(
        client,
        project_path
    )

    workflow_id = created.json()["workflow"]["id"]

    response = client.post(
        f"/api/project-workflows/{workflow_id}/start"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["message"] == (
        "Project workflow execution finished."
    )

    result = data["workflow"]

    assert result["status"] == "completed"
    assert result["project_id"] is not None

    assert all(
        step["status"] == "completed"
        for step in result["steps"]
    )


def test_failed_workflow_can_resume_through_api(
    client,
    monkeypatch,
    tmp_path
):
    project_path = tmp_path / "resume_api_project"
    project_path.mkdir()

    scan_calls = {"count": 0}

    def scanner_with_temporary_failure(path):
        scan_calls["count"] += 1

        if scan_calls["count"] == 1:
            raise RuntimeError("Temporary scanner failure")

        return {
            "scanned_file_count": 3,
            "warnings": []
        }

    monkeypatch.setattr(
        workflow,
        "scan_project",
        scanner_with_temporary_failure
    )

    monkeypatch.setattr(
        workflow,
        "understand_project",
        lambda path, scan_report: {
            "project_type": "Python"
        }
    )

    created = create_workflow_request(
        client,
        project_path
    )

    workflow_id = created.json()["workflow"]["id"]

    # First API attempt should fail during scanning.
    start_response = client.post(
        f"/api/project-workflows/{workflow_id}/start"
    )

    assert start_response.status_code == 200

    failed_workflow = start_response.json()["workflow"]

    assert failed_workflow["status"] == "failed"

    # Resume through the API.
    resume_response = client.post(
        f"/api/project-workflows/{workflow_id}/resume"
    )

    assert resume_response.status_code == 200

    data = resume_response.json()

    assert data["message"] == (
        "Workflow resume operation finished."
    )

    resumed_workflow = data["workflow"]

    assert resumed_workflow["status"] == "completed"
    assert scan_calls["count"] == 2

    assert all(
        step["status"] == "completed"
        for step in resumed_workflow["steps"]
    )


def test_unknown_workflow_returns_404(client):
    response = client.post(
        "/api/project-workflows/unknown-id/start"
    )

    assert response.status_code == 404


def test_unknown_workflow_get_and_steps_return_404(client):
    workflow_id = "unknown-workflow-id"

    get_response = client.get(
        f"/api/project-workflows/{workflow_id}"
    )

    assert get_response.status_code == 404

    steps_response = client.get(
        f"/api/project-workflows/{workflow_id}/steps"
    )

    assert steps_response.status_code == 404


def test_unknown_workflow_resume_returns_404(client):
    response = client.post(
        "/api/project-workflows/unknown-id/resume"
    )

    assert response.status_code == 404


def test_create_workflow_rejects_empty_project_path(client):
    response = client.post(
        "/api/project-workflows",
        json={
            "project_path": "",
            "metadata": {}
        }
    )

    assert response.status_code == 422
