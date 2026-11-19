
import sqlite3
from pathlib import Path

import pytest
import database


@pytest.fixture
def workflow_modules(monkeypatch, tmp_path):
    """
    Load workflow modules with an isolated temporary SQLite database.
    Never connect workflow tests to the real qa_platform.db.
    """

    test_db_path = tmp_path / "test_qa_platform.db"

    def test_get_connection():
        conn = sqlite3.connect(
            test_db_path,
            timeout=10.0,
            factory=database.ClosingConnection
        )

        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 10000")

        return conn

    # Patch the database connection before importing workflow modules.
    monkeypatch.setattr(
        database,
        "get_connection",
        test_get_connection
    )

    import project_registry as registry
    import project_workflow as workflow

    # Both modules import get_connection directly.
    monkeypatch.setattr(
        registry,
        "get_connection",
        test_get_connection
    )

    monkeypatch.setattr(
        workflow,
        "get_connection",
        test_get_connection
    )

    # Initialize the required tables in the temporary database.
    registry.initialize_project_registry()
    workflow.initialize_workflow_tables()

    return registry, workflow


def test_create_workflow_initializes_pending_steps(
    workflow_modules,
    tmp_path
):
    registry, workflow = workflow_modules

    project_path = tmp_path / "sample_project"
    project_path.mkdir()

    result = workflow.create_workflow(
        str(project_path),
        metadata={"source": "pytest"}
    )

    assert result is not None
    assert result["status"] == "pending"
    assert result["metadata"] == {"source": "pytest"}

    assert [
        step["step_name"] for step in result["steps"]
    ] == [
        "registration",
        "scanning",
        "understanding"
    ]

    assert all(
        step["status"] == "pending"
        for step in result["steps"]
    )


def test_complete_workflow_registration_scanning_understanding(
    workflow_modules,
    monkeypatch,
    tmp_path
):
    registry, workflow = workflow_modules

    project_path = tmp_path / "complete_project"
    project_path.mkdir()

    scan_report = {
        "scanned_file_count": 5,
        "warnings": [],
        "files": ["main.py", "requirements.txt"]
    }

    understanding_report = {
        "project_type": "Python",
        "frameworks": ["FastAPI"],
        "summary": "Sample project"
    }

    monkeypatch.setattr(
        workflow,
        "scan_project",
        lambda path: scan_report
    )

    monkeypatch.setattr(
        workflow,
        "understand_project",
        lambda path, scan_report: understanding_report
    )

    created = workflow.create_workflow(
        str(project_path),
        metadata={"environment": "test"}
    )

    result = workflow.run_workflow(created["id"])

    assert result["status"] == "completed"
    assert result["current_step"] is None
    assert result["error_message"] is None
    assert result["completed_at"] is not None

    steps = {
        step["step_name"]: step
        for step in result["steps"]
    }

    assert all(
        steps[name]["status"] == "completed"
        for name in workflow.WORKFLOW_STEPS
    )

    project_id = result["project_id"]

    project = registry.get_project(project_id)

    assert project is not None
    assert project["root_path"] == str(project_path.resolve())

    scans = registry.list_project_scans(project_id)

    assert len(scans) == 1
    assert scans[0]["scan_status"] == "completed"

    understandings = registry.list_project_understandings(
        project_id
    )

    assert len(understandings) == 1
    assert understandings[0]["analysis_status"] == "completed"


def test_workflow_reuses_existing_registered_project(
    workflow_modules,
    monkeypatch,
    tmp_path
):
    registry, workflow = workflow_modules

    project_path = tmp_path / "existing_project"
    project_path.mkdir()

    existing_project = registry.register_project(
        str(project_path),
        metadata={"owner": "existing"}
    )

    monkeypatch.setattr(
        workflow,
        "scan_project",
        lambda path: {
            "scanned_file_count": 2,
            "warnings": []
        }
    )

    monkeypatch.setattr(
        workflow,
        "understand_project",
        lambda path, scan_report: {
            "project_type": "Python"
        }
    )

    created = workflow.create_workflow(
        str(project_path),
        metadata={"owner": "workflow"}
    )

    result = workflow.run_workflow(created["id"])

    assert result["status"] == "completed"

    # The existing project must be reused.
    assert result["project_id"] == existing_project["id"]

    # No duplicate project should be registered.
    projects = registry.list_projects()

    assert len(projects) == 1

    # Existing project metadata must remain unchanged.
    saved_project = registry.get_project(
        existing_project["id"]
    )

    assert saved_project["metadata"] == {
        "owner": "existing"
    }


def test_failed_workflow_resumes_without_repeating_completed_steps(
    workflow_modules,
    monkeypatch,
    tmp_path
):
    registry, workflow = workflow_modules

    project_path = tmp_path / "resume_project"
    project_path.mkdir()

    scan_calls = {"count": 0}

    def scan_with_temporary_failure(path):
        scan_calls["count"] += 1

        if scan_calls["count"] == 1:
            raise RuntimeError("Temporary scanner failure")

        return {
            "scanned_file_count": 4,
            "warnings": []
        }

    monkeypatch.setattr(
        workflow,
        "scan_project",
        scan_with_temporary_failure
    )

    monkeypatch.setattr(
        workflow,
        "understand_project",
        lambda path, scan_report: {
            "project_type": "Python",
            "summary": "Understanding completed"
        }
    )

    created = workflow.create_workflow(
        str(project_path)
    )

    # First attempt: scanning fails.
    failed_result = workflow.run_workflow(
        created["id"]
    )

    assert failed_result["status"] == "failed"
    assert failed_result["error_message"] == (
        "Temporary scanner failure"
    )

    first_steps = {
        step["step_name"]: step
        for step in failed_result["steps"]
    }

    assert first_steps["registration"]["status"] == "completed"
    assert first_steps["scanning"]["status"] == "failed"
    assert first_steps["understanding"]["status"] == "pending"

    assert scan_calls["count"] == 1

    # Second attempt: resume the failed workflow.
    resumed_result = workflow.resume_workflow(
        created["id"]
    )

    assert resumed_result["status"] == "completed"

    # Scanner should have been called exactly twice.
    assert scan_calls["count"] == 2

    # Registration must not create another project.
    projects = registry.list_projects()

    assert len(projects) == 1

    final_steps = {
        step["step_name"]: step
        for step in resumed_result["steps"]
    }

    assert all(
        final_steps[name]["status"] == "completed"
        for name in workflow.WORKFLOW_STEPS
    )

    assert len(
        registry.list_project_scans(
            resumed_result["project_id"]
        )
    ) == 1

    assert len(
        registry.list_project_understandings(
            resumed_result["project_id"]
        )
    ) == 1


def test_run_workflow_raises_for_unknown_workflow(
    workflow_modules
):
    registry, workflow = workflow_modules

    with pytest.raises(
        LookupError,
        match="Workflow not found"
    ):
        workflow.run_workflow("unknown-workflow-id")


def test_resume_completed_workflow_does_not_execute_again(
    workflow_modules,
    monkeypatch,
    tmp_path
):
    registry, workflow = workflow_modules

    project_path = tmp_path / "completed_project"
    project_path.mkdir()

    monkeypatch.setattr(
        workflow,
        "scan_project",
        lambda path: {
            "scanned_file_count": 1,
            "warnings": []
        }
    )

    monkeypatch.setattr(
        workflow,
        "understand_project",
        lambda path, scan_report: {
            "project_type": "Python"
        }
    )

    created = workflow.create_workflow(
        str(project_path)
    )

    completed = workflow.run_workflow(created["id"])

    assert completed["status"] == "completed"

    # Any further execution attempt should leave it unchanged.
    monkeypatch.setattr(
        workflow,
        "scan_project",
        lambda path: pytest.fail(
            "Completed workflow must not scan again"
        )
    )

    resumed = workflow.resume_workflow(created["id"])

    assert resumed["status"] == "completed"
    assert resumed["project_id"] == completed["project_id"]
