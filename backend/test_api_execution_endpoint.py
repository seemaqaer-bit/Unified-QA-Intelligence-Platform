import main
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    return TestClient(main.app)


def test_api_execution_endpoint_saves_result(client, monkeypatch):
    captured = {}

    def mock_execute_api_test(config):
        captured["config"] = config
        return {
            "test_id": "API-001",
            "name": "Verify GET user",
            "status": "passed",
            "duration_ms": 250,
            "retry_count": 0,
            "failure_category": None,
            "error_message": None,
            "stack_trace": None
        }

    def mock_ingest_test_run(run):
        captured["run"] = run
        return {
            "message": "Test run ingested successfully",
            "run_id": run.run_id,
            "framework": run.framework,
            "total_tests": len(run.tests)
        }

    monkeypatch.setattr(main, "execute_api_test", mock_execute_api_test)
    monkeypatch.setattr(main, "ingest_test_run", mock_ingest_test_run)

    response = client.post(
        "/api/api-automation/execute",
        json={
            "project": "Unified QA Platform",
            "environment": "QA",
            "test_id": "API-001",
            "name": "Verify GET user",
            "method": "GET",
            "url": "https://example.com/api/users/1"
        }
    )

    assert response.status_code == 200
    data = response.json()

    assert data["execution"]["status"] == "passed"
    assert data["execution"]["test_id"] == "API-001"
    assert data["database"]["framework"] == "api"
    assert data["database"]["total_tests"] == 1

    assert captured["config"]["method"] == "GET"
    saved_run = captured["run"]

    assert saved_run.project == "Unified QA Platform"
    assert saved_run.framework == "api"
    assert saved_run.environment == "QA"
    assert len(saved_run.tests) == 1
    assert saved_run.tests[0].status == "passed"


def test_api_execution_endpoint_masks_secrets(client, monkeypatch):
    secret = "Bearer test-secret-987"

    def mock_execute_api_test(config):
        return {
            "test_id": "API-002",
            "name": "Verify unauthorized request",
            "status": "failed",
            "duration_ms": 100,
            "retry_count": 0,
            "failure_category": "assertion",
            "error_message": f"Request failed with {secret}",
            "stack_trace": None
        }

    def mock_ingest_test_run(run):
        return {
            "message": "Test run ingested successfully",
            "run_id": run.run_id,
            "framework": run.framework,
            "total_tests": len(run.tests)
        }

    monkeypatch.setattr(main, "execute_api_test", mock_execute_api_test)
    monkeypatch.setattr(main, "ingest_test_run", mock_ingest_test_run)

    response = client.post(
        "/api/api-automation/execute",
        json={
            "project": "Unified QA Platform",
            "test_id": "API-002",
            "name": "Verify unauthorized request",
            "method": "GET",
            "url": "https://example.com/api/users/1",
            "headers": {
                "Authorization": secret
            }
        }
    )

    assert response.status_code == 200
    assert response.json()["execution"]["status"] == "failed"
    assert secret not in response.text
