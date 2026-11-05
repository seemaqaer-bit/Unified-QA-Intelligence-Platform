
import json
import sqlite3
from pathlib import Path
from typing import Any
from uuid import uuid4
from datetime import datetime, timezone


DB_PATH = Path(__file__).resolve().parent / "qa_platform.db"


def current_timestamp():
    return datetime.now(timezone.utc).isoformat()


def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_project_registry():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_uid TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                root_path TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'active',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_scanned_at TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS project_scans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                scan_status TEXT NOT NULL,
                report_json TEXT NOT NULL,
                scanned_file_count INTEGER NOT NULL DEFAULT 0,
                warning_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id)
                    REFERENCES projects(id)
                    ON DELETE CASCADE
            )
        """)


def register_project(project_path: str, metadata=None):
    path = Path(project_path).expanduser().resolve()

    if not path.exists() or not path.is_dir():
        raise FileNotFoundError("Project directory not found.")

    metadata = metadata or {}
    timestamp = current_timestamp()

    try:
        with get_connection() as conn:
            cursor = conn.execute("""
                INSERT INTO projects (
                    project_uid,
                    name,
                    root_path,
                    status,
                    metadata_json,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                str(uuid4()),
                path.name,
                str(path),
                "active",
                json.dumps(metadata),
                timestamp,
                timestamp
            ))

            project_id = cursor.lastrowid

        return get_project(project_id)

    except sqlite3.IntegrityError as exc:
        raise ValueError("Project is already registered.") from exc


def _project_to_dict(row):
    if row is None:
        return None

    result = dict(row)

    try:
        result["metadata"] = json.loads(result.pop("metadata_json"))
    except (TypeError, json.JSONDecodeError):
        result["metadata"] = {}

    return result


def list_projects():
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT *
            FROM projects
            ORDER BY id DESC
        """).fetchall()

    return [_project_to_dict(row) for row in rows]


def get_project(project_id: int):
    with get_connection() as conn:
        row = conn.execute("""
            SELECT *
            FROM projects
            WHERE id = ?
        """, (project_id,)).fetchone()

    return _project_to_dict(row)


def save_project_scan(
    project_id: int,
    scan_report: dict[str, Any],
    scan_status: str = "completed"
):
    if not isinstance(scan_report, dict):
        raise ValueError("Scan report must be a dictionary.")

    if scan_status not in {"completed", "failed"}:
        raise ValueError("Invalid scan status.")

    scanned_file_count = (
        scan_report.get("scanned_file_count")
        or scan_report.get("total_files")
        or scan_report.get("file_count")
        or 0
    )

    warnings = scan_report.get("warnings", [])

    if not isinstance(warnings, list):
        warnings = []

    timestamp = current_timestamp()

    with get_connection() as conn:
        project = conn.execute(
            "SELECT id FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if project is None:
            raise ValueError("Registered project not found.")

        cursor = conn.execute("""
            INSERT INTO project_scans (
                project_id,
                scan_status,
                report_json,
                scanned_file_count,
                warning_count,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            project_id,
            scan_status,
            json.dumps(scan_report, default=str),
            int(scanned_file_count),
            len(warnings),
            timestamp
        ))

        scan_id = cursor.lastrowid

        conn.execute("""
            UPDATE projects
            SET last_scanned_at = ?, updated_at = ?
            WHERE id = ?
        """, (timestamp, timestamp, project_id))

    return {
        "id": scan_id,
        "project_id": project_id,
        "scan_status": scan_status,
        "scanned_file_count": int(scanned_file_count),
        "warning_count": len(warnings),
        "created_at": timestamp
    }


def list_project_scans(project_id: int):
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT *
            FROM project_scans
            WHERE project_id = ?
            ORDER BY id DESC
        """, (project_id,)).fetchall()

    return [dict(row) for row in rows]


def get_project_scan(scan_id: int):
    with get_connection() as conn:
        row = conn.execute("""
            SELECT
                s.*,
                p.name AS project_name,
                p.root_path
            FROM project_scans s
            JOIN projects p ON p.id = s.project_id
            WHERE s.id = ?
        """, (scan_id,)).fetchone()

    if row is None:
        return None

    result = dict(row)

    try:
        result["report"] = json.loads(result.pop("report_json"))
    except (TypeError, json.JSONDecodeError):
        result["report"] = {}

    return result


initialize_project_registry()
