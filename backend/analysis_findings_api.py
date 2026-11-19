
import hashlib
import json
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from database import get_connection


router = APIRouter(
    prefix="/api/analysis-findings",
    tags=["Analysis Findings"]
)


VALID_STATUSES = {
    "open",
    "in_progress",
    "resolved"
}


def current_timestamp():
    return datetime.now(timezone.utc).isoformat()


def initialize_analysis_findings():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS analysis_findings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                session_id TEXT NOT NULL,
                project_id INTEGER NOT NULL,

                fingerprint TEXT NOT NULL,
                category TEXT NOT NULL,
                severity TEXT NOT NULL,

                component TEXT,
                manifest TEXT,
                package TEXT,

                message TEXT NOT NULL,
                recommendation TEXT,

                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (
                        status IN (
                            'open',
                            'in_progress',
                            'resolved'
                        )
                    ),

                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,

                FOREIGN KEY(session_id)
                    REFERENCES analysis_sessions(id)
                    ON DELETE CASCADE,

                FOREIGN KEY(project_id)
                    REFERENCES projects(id)
                    ON DELETE CASCADE,

                UNIQUE(session_id, fingerprint)
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_analysis_findings_session
            ON analysis_findings(session_id)
        """)

                # Store remediation status change history.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS analysis_finding_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                finding_id INTEGER NOT NULL,

                previous_status TEXT,
                new_status TEXT NOT NULL,

                changed_at TEXT NOT NULL,
                changed_by TEXT,

                FOREIGN KEY(finding_id)
                    REFERENCES analysis_findings(id)
                    ON DELETE CASCADE
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_analysis_finding_history_finding
            ON analysis_finding_history(finding_id, changed_at)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_analysis_findings_project
            ON analysis_findings(project_id, status)
        """)


initialize_analysis_findings()


class UpdateFindingStatusRequest(BaseModel):
    status: str = Field(
        ...,
        description="open, in_progress, or resolved"
    )


def make_fingerprint(session_id, component, manifest, finding):
    identity = {
        "session_id": session_id,
        "component": component,
        "manifest": manifest,
        "category": finding.get("category"),
        "package": finding.get("package"),
        "message": finding.get("message")
    }

    encoded = json.dumps(
        identity,
        sort_keys=True,
        default=str
    )

    return hashlib.sha256(
        encoded.encode("utf-8")
    ).hexdigest()


def synchronize_session_findings(session_id):
    with get_connection() as conn:
        session = conn.execute("""
            SELECT id, project_id, status, result_json
            FROM analysis_sessions
            WHERE id = ?
        """, (session_id,)).fetchone()

        if session is None:
            raise HTTPException(
                status_code=404,
                detail="Analysis session not found."
            )

        if session["status"] != "completed":
            raise HTTPException(
                status_code=409,
                detail="Findings are available only for completed analyses."
            )

        try:
            result = json.loads(session["result_json"] or "{}")
        except json.JSONDecodeError:
            raise HTTPException(
                status_code=500,
                detail="Analysis result contains invalid JSON."
            )

        risk_analysis = (
            result.get("dependency_analysis", {})
            .get("risk_analysis", {})
        )

        now = current_timestamp()
        inserted_count = 0

        for component_report in risk_analysis.get("components", []):
            component = component_report.get("component")
            manifest = component_report.get("manifest")

            for finding in component_report.get("findings", []):
                fingerprint = make_fingerprint(
                    session_id,
                    component,
                    manifest,
                    finding
                )

                cursor = conn.execute("""
                    INSERT OR IGNORE INTO analysis_findings (
                        session_id,
                        project_id,
                        fingerprint,
                        category,
                        severity,
                        component,
                        manifest,
                        package,
                        message,
                        recommendation,
                        status,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)
                """, (
                    session_id,
                    session["project_id"],
                    fingerprint,
                    finding.get("category") or "uncategorized",
                    finding.get("severity") or "low",
                    component,
                    manifest,
                    finding.get("package"),
                    finding.get("message") or "No description provided.",
                    finding.get("recommendation"),
                    now,
                    now
                ))

                inserted_count += cursor.rowcount

        total = conn.execute("""
            SELECT COUNT(*)
            FROM analysis_findings
            WHERE session_id = ?
        """, (session_id,)).fetchone()[0]

    return {
        "session_id": session_id,
        "inserted_count": inserted_count,
        "total_findings": total
    }


@router.post("/sessions/{session_id}/synchronize")
def synchronize_findings(session_id: str):
    return synchronize_session_findings(session_id)


@router.get("/sessions/{session_id}")
def get_session_findings(session_id: str):
    with get_connection() as conn:
        session = conn.execute("""
            SELECT id
            FROM analysis_sessions
            WHERE id = ?
        """, (session_id,)).fetchone()

        if session is None:
            raise HTTPException(
                status_code=404,
                detail="Analysis session not found."
            )

        rows = conn.execute("""
            SELECT *
            FROM analysis_findings
            WHERE session_id = ?
            ORDER BY
                CASE severity
                    WHEN 'high' THEN 1
                    WHEN 'medium' THEN 2
                    WHEN 'low' THEN 3
                    ELSE 4
                END,
                created_at DESC
        """, (session_id,)).fetchall()

    return {
        "session_id": session_id,
        "total": len(rows),
        "findings": [dict(row) for row in rows]
    }

@router.get("/{finding_id}/history")
def get_finding_history(finding_id: int):
    with get_connection() as conn:
        finding = conn.execute("""
            SELECT id
            FROM analysis_findings
            WHERE id = ?
        """, (finding_id,)).fetchone()

        if finding is None:
            raise HTTPException(
                status_code=404,
                detail="Analysis finding not found."
            )

        rows = conn.execute("""
            SELECT
                id,
                finding_id,
                previous_status,
                new_status,
                changed_at,
                changed_by
            FROM analysis_finding_history
            WHERE finding_id = ?
            ORDER BY changed_at DESC, id DESC
        """, (finding_id,)).fetchall()

    return {
        "finding_id": finding_id,
        "total": len(rows),
        "history": [dict(row) for row in rows]
    }

@router.patch("/{finding_id}/status")
def update_finding_status(
    finding_id: int,
    request: UpdateFindingStatusRequest
):
    if request.status not in VALID_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=(
                "Invalid status. Use open, "
                "in_progress, or resolved."
            )
        )

    updated_at = current_timestamp()

    with get_connection() as conn:
        existing = conn.execute("""
            SELECT id, status
            FROM analysis_findings
            WHERE id = ?
        """, (finding_id,)).fetchone()

        if existing is None:
            raise HTTPException(
                status_code=404,
                detail="Analysis finding not found."
            )

        previous_status = existing["status"]

        if previous_status != request.status:
            conn.execute("""
                UPDATE analysis_findings
                SET status = ?,
                    updated_at = ?
                WHERE id = ?
            """, (
                request.status,
                updated_at,
                finding_id
            ))

            conn.execute("""
                INSERT INTO analysis_finding_history (
                    finding_id,
                    previous_status,
                    new_status,
                    changed_at,
                    changed_by
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                finding_id,
                previous_status,
                request.status,
                updated_at,
                None
            ))

        row = conn.execute("""
            SELECT *
            FROM analysis_findings
            WHERE id = ?
        """, (finding_id,)).fetchone()

    return {
        "message": "Finding status updated.",
        "finding": dict(row)
    }