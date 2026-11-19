
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from database import get_connection





def current_timestamp():
    return datetime.now(timezone.utc).isoformat()


def compare_project_scans(baseline_scan_id: int, target_scan_id: int):
    """
    Compare two saved scans belonging to the same project.
    Live SQLite database files are excluded from file-level comparison.
    """

    baseline = get_project_scan(baseline_scan_id)
    target = get_project_scan(target_scan_id)

    if baseline is None:
        raise LookupError(f"Baseline scan {baseline_scan_id} not found.")

    if target is None:
        raise LookupError(f"Target scan {target_scan_id} not found.")

    if baseline["project_id"] != target["project_id"]:
        raise ValueError("Both scans must belong to the same project.")

    baseline_report = baseline.get("report") or {}
    target_report = target.get("report") or {}

    def safe_number(value):
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    def safe_list(report, key):
        value = report.get(key, [])
        return value if isinstance(value, list) else []

    def normalize_item(item):
        if isinstance(item, (dict, list)):
            return json.dumps(item, sort_keys=True, default=str)
        return str(item)

    def compare_lists(key):
        before = safe_list(baseline_report, key)
        after = safe_list(target_report, key)

        before_map = {normalize_item(item): item for item in before}
        after_map = {normalize_item(item): item for item in after}

        added = [
            after_map[item]
            for item in sorted(after_map.keys() - before_map.keys())
        ]
        removed = [
            before_map[item]
            for item in sorted(before_map.keys() - after_map.keys())
        ]

        return {
            "added": added,
            "removed": removed,
            "before_count": len(before),
            "after_count": len(after)
        }

    def compare_metric(key):
        before = safe_number(baseline_report.get(key, 0))
        after = safe_number(target_report.get(key, 0))

        return {
            "before": before,
            "after": after,
            "change": after - before
        }

    # File-level comparison
    baseline_inventory = baseline_report.get("file_inventory")
    target_inventory = target_report.get("file_inventory")

    inventory_available = (
        isinstance(baseline_inventory, list)
        and isinstance(target_inventory, list)
    )

    file_changes = {
        "compared_file_count": 0,
        "excluded_file_count": 0,
        "available": inventory_available,
        "added": [],
        "removed": [],
        "modified": [],
        "unchanged": [],
        "unverified": [],
        "before_count": (
            len(baseline_inventory)
            if isinstance(baseline_inventory, list) else 0
        ),
        "after_count": (
            len(target_inventory)
            if isinstance(target_inventory, list) else 0
        )
    }

    compared_file_count = 0
    excluded_file_count = 0
    if inventory_available:

        def make_inventory_map(items):
            result = {}

            excluded_files = {
                "backend/qa_platform.db",
                "backend/qa_platform.db-wal",
                "backend/qa_platform.db-shm",
            }

            for item in items:
                if not isinstance(item, dict):
                    continue

                path = item.get("path")

                if not isinstance(path, str) or not path.strip():
                    continue

                normalized_path = path.replace("\\", "/").casefold()

                if normalized_path in excluded_files:
                    continue

                result[normalized_path] = item

            return result

        before_files = make_inventory_map(baseline_inventory)
        after_files = make_inventory_map(target_inventory)
        compared_file_count = len(
            set(before_files.keys()) | set(after_files.keys())
        )

        excluded_files = {
            "backend/qa_platform.db",
            "backend/qa_platform.db-wal",
            "backend/qa_platform.db-shm",
        }

        excluded_paths = set()

        for item in baseline_inventory + target_inventory:
            if isinstance(item, dict):
                path = item.get("path")

                if isinstance(path, str):
                    normalized_path = path.replace("\\", "/").casefold()

                    if normalized_path in excluded_files:
                        excluded_paths.add(normalized_path)

        excluded_file_count = len(excluded_paths)

        before_paths = set(before_files)
        after_paths = set(after_files)

        for path in sorted(after_paths - before_paths):
            file_changes["added"].append(after_files[path])

        for path in sorted(before_paths - after_paths):
            file_changes["removed"].append(before_files[path])

        for path in sorted(before_paths & after_paths):
            old_file = before_files[path]
            new_file = after_files[path]

            old_hash = old_file.get("sha256")
            new_hash = new_file.get("sha256")

            if not old_hash or not new_hash:
                file_changes["unverified"].append(new_file)

            elif old_hash != new_hash:
                file_changes["modified"].append({
                    "path": new_file["path"],
                    "before_size_bytes": old_file.get("size_bytes"),
                    "after_size_bytes": new_file.get("size_bytes"),
                    "before_sha256": old_hash,
                    "after_sha256": new_hash
                })

            else:
                file_changes["unchanged"].append(new_file["path"])

    file_changes["added_count"] = len(file_changes["added"])
    file_changes["removed_count"] = len(file_changes["removed"])
    file_changes["modified_count"] = len(file_changes["modified"])
    file_changes["unchanged_count"] = len(file_changes["unchanged"])
    file_changes["unverified_count"] = len(file_changes["unverified"])
    file_changes["compared_file_count"] = compared_file_count
    file_changes["excluded_file_count"] = excluded_file_count

    return {
        "project": {
            "id": baseline["project_id"],
            "name": baseline.get("project_name"),
            "root_path": baseline.get("root_path")
        },
        "baseline_scan": {
            "id": baseline["id"],
            "status": baseline["scan_status"],
            "created_at": baseline["created_at"]
        },
        "target_scan": {
            "id": target["id"],
            "status": target["scan_status"],
            "created_at": target["created_at"]
        },
        "summary": {
            "scanned_file_count": compare_metric("scanned_file_count"),
            "directory_count": compare_metric("directory_count"),
            "skipped_file_count": compare_metric("skipped_file_count"),
            "warning_count": compare_metric("warning_count"),
            "scan_status_changed": (
                baseline["scan_status"] != target["scan_status"]
            )
        },
        "changes": {
            "languages": compare_lists("languages"),
            "dependency_manifests": compare_lists("dependency_manifests"),
            "directories": compare_lists("directories"),
            "warnings": compare_lists("warnings"),
            "files": file_changes
        }
    }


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
        conn.execute("""
            CREATE TABLE IF NOT EXISTS project_understandings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                scan_id INTEGER,
                analysis_status TEXT NOT NULL DEFAULT 'completed',
                report_json TEXT NOT NULL,
                created_at TEXT NOT NULL,

                FOREIGN KEY(project_id)
                    REFERENCES projects(id)
                    ON DELETE CASCADE,

                FOREIGN KEY(scan_id)
                    REFERENCES project_scans(id)
                    ON DELETE SET NULL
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

def save_project_understanding(
    project_id: int,
    report: dict[str, Any],
    scan_id: int | None = None,
    analysis_status: str = "completed"
):
    if not isinstance(report, dict):
        raise ValueError("Understanding report must be a dictionary.")

    if analysis_status not in {"completed", "failed"}:
        raise ValueError("Invalid analysis status.")

    timestamp = current_timestamp()

    with get_connection() as conn:
        project = conn.execute(
            "SELECT id FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if project is None:
            raise ValueError("Registered project not found.")

        if scan_id is not None:
            scan = conn.execute("""
                SELECT id
                FROM project_scans
                WHERE id = ? AND project_id = ?
            """, (scan_id, project_id)).fetchone()

            if scan is None:
                raise ValueError(
                    "Scan not found or does not belong to this project."
                )

        cursor = conn.execute("""
            INSERT INTO project_understandings (
                project_id,
                scan_id,
                analysis_status,
                report_json,
                created_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            project_id,
            scan_id,
            analysis_status,
            json.dumps(report, default=str),
            timestamp
        ))

        understanding_id = cursor.lastrowid

    return {
        "id": understanding_id,
        "project_id": project_id,
        "scan_id": scan_id,
        "analysis_status": analysis_status,
        "created_at": timestamp
    }


def list_project_understandings(project_id: int):
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT
                id,
                project_id,
                scan_id,
                analysis_status,
                created_at
            FROM project_understandings
            WHERE project_id = ?
            ORDER BY id DESC
        """, (project_id,)).fetchall()

    return [dict(row) for row in rows]


def get_project_understanding(understanding_id: int):
    with get_connection() as conn:
        row = conn.execute("""
            SELECT
                u.*,
                p.name AS project_name,
                p.root_path
            FROM project_understandings u
            JOIN projects p ON p.id = u.project_id
            WHERE u.id = ?
        """, (understanding_id,)).fetchone()

    if row is None:
        return None

    result = dict(row)

    try:
        result["report"] = json.loads(result.pop("report_json"))
    except (TypeError, json.JSONDecodeError):
        result["report"] = {}

    return result



initialize_project_registry()
