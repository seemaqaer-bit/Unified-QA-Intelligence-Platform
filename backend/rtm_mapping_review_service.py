
from contextlib import contextmanager

from database import get_connection


VALID_DECISIONS = {
    "confirmed",
    "needs_correction"
}


@contextmanager
def _managed_connection():
    conn = get_connection()

    try:
        with conn:
            yield conn
    finally:
        conn.close()


def create_rtm_mapping_review(
    mapping_id,
    decision,
    reviewed_by,
    reviewer_comments=None
):
    decision = str(decision).strip().lower()
    reviewed_by = str(reviewed_by).strip()

    if decision not in VALID_DECISIONS:
        raise ValueError(
            "Invalid decision. Allowed values: "
            "confirmed, needs_correction."
        )

    if not reviewed_by:
        raise ValueError("Reviewer name is required.")

    if reviewer_comments is not None:
        reviewer_comments = str(reviewer_comments).strip()
        if not reviewer_comments:
            reviewer_comments = None

    with _managed_connection() as conn:

        mapping = conn.execute("""
            SELECT id
            FROM requirement_test_case_map
            WHERE id = ?
        """, (mapping_id,)).fetchone()

        if mapping is None:
            raise ValueError("RTM mapping not found.")

        cursor = conn.execute("""
            INSERT INTO rtm_mapping_reviews (
                mapping_id,
                decision,
                reviewed_by,
                reviewer_comments
            )
            VALUES (?, ?, ?, ?)
        """, (
            mapping_id,
            decision,
            reviewed_by,
            reviewer_comments
        ))

        review_id = cursor.lastrowid

        review = conn.execute("""
            SELECT
                id AS review_id,
                mapping_id,
                decision,
                reviewed_by,
                reviewer_comments,
                reviewed_at
            FROM rtm_mapping_reviews
            WHERE id = ?
        """, (review_id,)).fetchone()

        return dict(review)


def get_rtm_mapping_review_history(mapping_id):

    with _managed_connection() as conn:

        mapping = conn.execute("""
            SELECT id
            FROM requirement_test_case_map
            WHERE id = ?
        """, (mapping_id,)).fetchone()

        if mapping is None:
            raise ValueError("RTM mapping not found.")

        rows = conn.execute("""
            SELECT
                id AS review_id,
                mapping_id,
                decision,
                reviewed_by,
                reviewer_comments,
                reviewed_at
            FROM rtm_mapping_reviews
            WHERE mapping_id = ?
            ORDER BY id DESC
        """, (mapping_id,)).fetchall()

        return [dict(row) for row in rows]
