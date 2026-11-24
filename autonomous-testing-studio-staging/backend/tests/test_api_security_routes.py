import json

import pytest
from fastapi.testclient import TestClient

from backend.main import app
import backend.services.javascript_report_ingestion as report_ingestion
import backend.routers.test_execution as test_execution_router


class FakeCursor:
    def __init__(self, one=None, many=None):
        self.one = one
        self.many = many or []

    def fetchone(self):
        return self.one

    def fetchall(self):
        return self.many


class FakeConnection:
    def __init__(self):
        self.write_statements = []
        self.closed = False
        self.committed = False
        self.rolled_back = False

    def execute(self, query, parameters=()):
        normalized = " ".join(query.split()).lower()

        if "from projects" in normalized:
            return FakeCursor(
                one={
                    "id": 987654,
                    "name": "Isolated API Security Test",
                    "application_url": "https://example.org/",
                    "environment": "staging",
                }
            )

        if "from project_test_authorizations" in normalized:
            return FakeCursor(many=[])

        if normalized.startswith(("insert ", "update ", "delete ")):
            self.write_statements.append(normalized)

        return FakeCursor()

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


@pytest.fixture
def fake_connection():
    return FakeConnection()


def test_report_import_rejects_missing_authorization(
    monkeypatch,
    fake_connection,
):
    monkeypatch.setattr(
        report_ingestion,
        "get_connection",
        lambda: fake_connection,
    )

    report = {
        "config": {"version": "1.65.1"},
        "suites": [
            {
                "title": "API Security Suite",
                "specs": [
                    {
                        "title": "Verify isolated report import",
                        "tests": [
                            {
                                "status": "expected",
                                "results": [
                                    {
                                        "status": "passed",
                                        "duration": 10,
                                        "retry": 0,
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        ],
    }

    with TestClient(app) as client:
        response = client.post(
            "/api/projects/987654/test-cases/100/javascript-scripts/200/import-report",
            data={"script_version": "1"},
            files={
                "report_file": (
                    "report.json",
                    json.dumps(report).encode("utf-8"),
                    "application/json",
                )
            },
        )

    assert response.status_code == 409
    assert "authorization" in response.json()["detail"].lower()
    assert fake_connection.write_statements == []
    assert fake_connection.closed


def test_browser_execution_rejects_missing_authorization(
    monkeypatch,
    fake_connection,
):
    monkeypatch.setattr(
        test_execution_router,
        "get_connection",
        lambda: fake_connection,
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/projects/987654/test-cases/100/execute",
            json={
                "execution_name": "Isolated authorization regression test"
            },
        )

    assert response.status_code == 403
    assert "authorization" in response.json()["detail"].lower()
    assert fake_connection.write_statements == []
    assert fake_connection.closed
