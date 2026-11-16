import hashlib

from backend.database import get_connection



def calculate_script_hash(script_content):
    """Generate SHA-256 hash for JavaScript script content."""

    return hashlib.sha256(
        script_content.encode("utf-8")
    ).hexdigest()


def save_javascript_script(project_id, test_case_id, script_content):
    """
    Save a new immutable version of a JavaScript test script.

    Only approved test cases belonging to the specified project
    can receive JavaScript scripts.
    """

    if not isinstance(script_content, str) or not script_content.strip():
        raise ValueError("JavaScript script content cannot be empty.")

    content_hash = calculate_script_hash(script_content)

    conn = get_connection()

    try:
        test_case = conn.execute(
            """
            SELECT
                tc.id,
                tc.project_id,
                tc.review_status,
                er.review_status AS requirement_review_status
            FROM test_cases tc
            LEFT JOIN extracted_requirements er
                ON er.id = tc.requirement_id
            WHERE tc.id = ?
              AND tc.project_id = ?
            """,
            (test_case_id, project_id)
        ).fetchone()

        if test_case is None:
            raise ValueError(
                "Test case not found in the specified project."
            )

        if test_case["review_status"] != "approved":
            raise ValueError(
                "Test case must be approved before creating a script."
            )

        if test_case["requirement_review_status"] != "approved":
            raise ValueError(
                "Parent requirement must be approved before creating a script."
            )

        latest = conn.execute(
            """
            SELECT MAX(version) AS latest_version
            FROM javascript_test_scripts
            WHERE test_case_id = ?
            """,
            (test_case_id,)
        ).fetchone()

        next_version = (latest["latest_version"] or 0) + 1

        cursor = conn.execute(
            """
            INSERT INTO javascript_test_scripts (
                project_id,
                test_case_id,
                version,
                script_content,
                content_sha256,
                review_status
            )
            VALUES (?, ?, ?, ?, ?, 'pending')
            """,
            (
                project_id,
                test_case_id,
                next_version,
                script_content,
                content_hash
            )
        )

        script_id = cursor.lastrowid
        conn.commit()

        return {
            "script_id": script_id,
            "project_id": project_id,
            "test_case_id": test_case_id,
            "version": next_version,
            "review_status": "pending",
            "content_sha256": content_hash
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def get_latest_javascript_script(project_id, test_case_id):
    """Retrieve the latest JavaScript script and verify its hash."""

    conn = get_connection()

    try:
        script = conn.execute(
            """
            SELECT *
            FROM javascript_test_scripts
            WHERE project_id = ?
              AND test_case_id = ?
            ORDER BY version DESC
            LIMIT 1
            """,
            (project_id, test_case_id)
        ).fetchone()

        if script is None:
            return None

        result = dict(script)

        actual_hash = calculate_script_hash(
            result["script_content"]
        )

        result["hash_valid"] = (
            actual_hash == result["content_sha256"]
        )

        return result

    finally:
        conn.close()


def is_javascript_script_approved(project_id, test_case_id):
    """Check approval status and verify script integrity."""

    script = get_latest_javascript_script(
        project_id,
        test_case_id
    )

    if script is None:
        return False

    return (
        script["review_status"] == "approved"
        and script["hash_valid"]
    )
