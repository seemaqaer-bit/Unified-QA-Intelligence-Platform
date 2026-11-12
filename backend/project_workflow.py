
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from database import get_connection
import project_registry as registry
from project_scanner import scan_project
from project_understanding import understand_project


WORKFLOW_STEPS = [
    "registration",
    "scanning",
    "understanding",
]


def current_timestamp():
    return datetime.now(timezone.utc).isoformat()


def initialize_workflow_tables():
    """Create workflow tables without modifying existing project tables."""

    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS project_workflows (
                id TEXT PRIMARY KEY,
                project_id INTEGER,
                project_path TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'pending',
                current_step TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                FOREIGN KEY(project_id)
                    REFERENCES projects(id)
                    ON DELETE SET NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS project_workflow_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workflow_id TEXT NOT NULL,
                step_name TEXT NOT NULL,
                step_order INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                output_json TEXT NOT NULL DEFAULT '{}',
                error_message TEXT,
                started_at TEXT,
                completed_at TEXT,
                updated_at TEXT NOT NULL,
                UNIQUE(workflow_id, step_name),
                FOREIGN KEY(workflow_id)
                    REFERENCES project_workflows(id)
                    ON DELETE CASCADE
            )
        """)


def create_workflow(project_path: str, metadata=None):
    path = Path(project_path).expanduser().resolve()

    workflow_id = str(uuid4())
    timestamp = current_timestamp()
    metadata = metadata or {}

    with get_connection() as conn:
        conn.execute("""
            INSERT INTO project_workflows (
                id,
                project_path,
                metadata_json,
                status,
                current_step,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, 'pending', ?, ?, ?)
        """, (
            workflow_id,
            str(path),
            json.dumps(metadata, default=str),
            WORKFLOW_STEPS[0],
            timestamp,
            timestamp
        ))

        for order, step_name in enumerate(WORKFLOW_STEPS, start=1):
            conn.execute("""
                INSERT INTO project_workflow_steps (
                    workflow_id,
                    step_name,
                    step_order,
                    status,
                    updated_at
                )
                VALUES (?, ?, ?, 'pending', ?)
            """, (
                workflow_id,
                step_name,
                order,
                timestamp
            ))

    return get_workflow(workflow_id)


def get_workflow(workflow_id: str):
    with get_connection() as conn:
        workflow = conn.execute("""
            SELECT *
            FROM project_workflows
            WHERE id = ?
        """, (workflow_id,)).fetchone()

        if workflow is None:
            return None

        steps = conn.execute("""
            SELECT *
            FROM project_workflow_steps
            WHERE workflow_id = ?
            ORDER BY step_order
        """, (workflow_id,)).fetchall()

    result = dict(workflow)

    try:
        result["metadata"] = json.loads(
            result.pop("metadata_json")
        )
    except (TypeError, json.JSONDecodeError):
        result["metadata"] = {}

    result["steps"] = []

    for step in steps:
        item = dict(step)

        try:
            item["output"] = json.loads(
                item.pop("output_json")
            )
        except (TypeError, json.JSONDecodeError):
            item["output"] = {}

        result["steps"].append(item)

    return result


def _update_workflow(workflow_id, **fields):
    if not fields:
        return

    allowed_fields = {
        "project_id",
        "status",
        "current_step",
        "error_message",
        "completed_at",
    }

    if not set(fields).issubset(allowed_fields):
        raise ValueError("Invalid workflow update field.")

    fields["updated_at"] = current_timestamp()

    assignments = ", ".join(
        f"{field} = ?" for field in fields
    )

    values = list(fields.values())
    values.append(workflow_id)

    with get_connection() as conn:
        conn.execute(
            f"""
            UPDATE project_workflows
            SET {assignments}
            WHERE id = ?
            """,
            values
        )


def _update_step(
    workflow_id,
    step_name,
    status,
    output=None,
    error_message=None,
    started_at=None,
    completed_at=None
):
    timestamp = current_timestamp()

    with get_connection() as conn:
        conn.execute("""
            UPDATE project_workflow_steps
            SET status = ?,
                output_json = ?,
                error_message = ?,
                started_at = COALESCE(?, started_at),
                completed_at = ?,
                updated_at = ?
            WHERE workflow_id = ?
              AND step_name = ?
        """, (
            status,
            json.dumps(output or {}, default=str),
            error_message,
            started_at,
            completed_at,
            timestamp,
            workflow_id,
            step_name
        ))


def _get_step_output(workflow_id, step_name):
    with get_connection() as conn:
        row = conn.execute("""
            SELECT output_json
            FROM project_workflow_steps
            WHERE workflow_id = ?
              AND step_name = ?
        """, (workflow_id, step_name)).fetchone()

    if row is None:
        raise LookupError(f"Workflow step not found: {step_name}")

    try:
        return json.loads(row["output_json"])
    except (TypeError, json.JSONDecodeError):
        return {}


def _register_or_reuse_project(project_path, metadata):
    path = Path(project_path).expanduser().resolve()

    if not path.exists() or not path.is_dir():
        raise FileNotFoundError(
            f"Project directory not found: {path}"
        )

    normalized_path = str(path).casefold()

    for project in registry.list_projects():
        existing_path = str(
            Path(project["root_path"]).resolve()
        ).casefold()

        if existing_path == normalized_path:
            return project

    return registry.register_project(
        str(path),
        metadata=metadata
    )


def _execute_step(workflow, step_name):
    workflow_id = workflow["id"]
    project_path = workflow["project_path"]

    if step_name == "registration":
        project = _register_or_reuse_project(
            project_path,
            workflow["metadata"]
        )

        _update_workflow(
            workflow_id,
            project_id=project["id"]
        )

        return {
            "project_id": project["id"],
            "project_name": project["name"],
            "root_path": project["root_path"]
        }

    if step_name == "scanning":
        project_id = workflow["project_id"]

        if not project_id:
            raise ValueError(
                "Project registration must complete before scanning."
            )

        project = registry.get_project(project_id)

        if not project:
            raise LookupError("Registered project not found.")

        report = scan_project(project["root_path"])

        if not isinstance(report, dict):
            raise ValueError("Scanner must return a dictionary report.")

        saved_scan = registry.save_project_scan(
            project_id=project_id,
            scan_report=report,
            scan_status="completed"
        )

        return {
            "project_id": project_id,
            "scan_id": saved_scan["id"],
            "scan_status": saved_scan["scan_status"],
            "report": report
        }

    if step_name == "understanding":
        project_id = workflow["project_id"]

        scan_output = _get_step_output(
            workflow_id,
            "scanning"
        )

        scan_report = scan_output.get("report")
        scan_id = scan_output.get("scan_id")

        if not isinstance(scan_report, dict) or not scan_id:
            raise ValueError(
                "Completed scan report is required for understanding."
            )

        project = registry.get_project(project_id)

        if not project:
            raise LookupError("Registered project not found.")

        report = understand_project(
            project["root_path"],
            scan_report=scan_report
        )

        if not isinstance(report, dict):
            raise ValueError(
                "Project understanding must return a dictionary."
            )

        saved_understanding = registry.save_project_understanding(
            project_id=project_id,
            scan_id=scan_id,
            report=report,
            analysis_status="completed"
        )

        return {
            "project_id": project_id,
            "scan_id": scan_id,
            "understanding_id": saved_understanding["id"],
            "analysis_status": saved_understanding["analysis_status"],
            "report": report
        }

    raise ValueError(f"Unsupported workflow step: {step_name}")


def run_workflow(workflow_id: str):
    workflow = get_workflow(workflow_id)

    if workflow is None:
        raise LookupError("Workflow not found.")

    if workflow["status"] == "completed":
        return workflow

    _update_workflow(
        workflow_id,
        status="running",
        error_message=None
    )

    for step in workflow["steps"]:
        step_name = step["step_name"]

        if step["status"] == "completed":
            continue

        _update_workflow(
            workflow_id,
            current_step=step_name
        )

        _update_step(
            workflow_id,
            step_name,
            status="running",
            error_message=None,
            started_at=current_timestamp()
        )

        try:
            latest_workflow = get_workflow(workflow_id)

            output = _execute_step(
                latest_workflow,
                step_name
            )

            _update_step(
                workflow_id,
                step_name,
                status="completed",
                output=output,
                completed_at=current_timestamp()
            )

        except Exception as exc:
            _update_step(
                workflow_id,
                step_name,
                status="failed",
                error_message=str(exc)
            )

            _update_workflow(
                workflow_id,
                status="failed",
                error_message=str(exc)
            )

            return get_workflow(workflow_id)

    _update_workflow(
        workflow_id,
        status="completed",
        current_step=None,
        error_message=None,
        completed_at=current_timestamp()
    )

    return get_workflow(workflow_id)


def resume_workflow(workflow_id: str):
    workflow = get_workflow(workflow_id)

    if workflow is None:
        raise LookupError("Workflow not found.")

    if workflow["status"] == "completed":
        return workflow

    return run_workflow(workflow_id)


initialize_workflow_tables()
