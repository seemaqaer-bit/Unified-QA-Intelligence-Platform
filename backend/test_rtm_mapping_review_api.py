import sqlite3
import tempfile
import unittest

from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from rtm_mapping_review_router import router


class TestRTMMappingReviewAPI(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.database_path = (
            Path(self.temp_dir.name) / "test_rtm_reviews.db"
        )

        self._create_test_database()

        self.connection_patch = patch(
            "rtm_mapping_review_service.get_connection",
            side_effect=self._get_connection
        )
        self.connection_patch.start()

        self.app = FastAPI()
        self.app.include_router(router)
        self.client = TestClient(self.app)

        self.mapping_id = 6

    def test_mapping_with_review_cannot_be_deleted(self):
        response = self.client.post(
            f"/api/rtm-mapping-reviews/{self.mapping_id}",
            json={
                "decision": "confirmed",
                "reviewed_by": "QA Reviewer",
                "reviewer_comments": "Foreign key verification"
            }
        )

        self.assertEqual(response.status_code, 201)

        with closing(sqlite3.connect(self.database_path)) as conn:
            conn.execute("PRAGMA foreign_keys = ON")

            with self.assertRaises(sqlite3.IntegrityError):
                with conn:
                    conn.execute(
                        """
                        DELETE FROM requirement_test_case_map
                        WHERE id = ?
                        """,
                        (self.mapping_id,)
                    )

            mapping = conn.execute(
                """
                SELECT id
                FROM requirement_test_case_map
                WHERE id = ?
                """,
                (self.mapping_id,)
            ).fetchone()

        self.assertIsNotNone(mapping)
    def _create_test_database(self):
        conn = sqlite3.connect(self.database_path)

        try:
            with conn:
                conn.execute("""
                    CREATE TABLE requirement_test_case_map (
                        id INTEGER PRIMARY KEY
                    )
                """)

                conn.execute("""
                    CREATE TABLE rtm_mapping_reviews (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        mapping_id INTEGER NOT NULL,
                        decision TEXT NOT NULL CHECK (
                            decision IN (
                                'confirmed',
                                'needs_correction'
                            )
                        ),
                        reviewed_by TEXT NOT NULL,
                        reviewer_comments TEXT,
                        reviewed_at TEXT NOT NULL
                            DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY(mapping_id)
                            REFERENCES requirement_test_case_map(id)
                            ON DELETE RESTRICT
                    )
                """)
                conn.execute("""
                    CREATE TRIGGER prevent_rtm_review_update
                    BEFORE UPDATE ON rtm_mapping_reviews
                    BEGIN
                        SELECT RAISE(
                            ABORT,
                            'RTM review history cannot be updated.'
                        );
                    END
                """)

                conn.execute("""
                    CREATE TRIGGER prevent_rtm_review_delete
                    BEFORE DELETE ON rtm_mapping_reviews
                    BEGIN
                        SELECT RAISE(
                            ABORT,
                            'RTM review history cannot be deleted.'
                        );
                    END
                """)
                conn.execute("""
                    INSERT INTO requirement_test_case_map (id)
                    VALUES (6)
                """)
        finally:
            conn.close()

    def tearDown(self):
        if hasattr(self, "client"):
            self.client.close()

        if hasattr(self, "connection_patch"):
            self.connection_patch.stop()

        self.temp_dir.cleanup()

    def _get_connection(self):
        conn = sqlite3.connect(self.database_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    

    def _review_count(self):

        with closing(
            sqlite3.connect(self.database_path)
        ) as conn:

            return conn.execute("""
                SELECT COUNT(*)
                FROM rtm_mapping_reviews
            """).fetchone()[0]

    def test_create_review_successfully(self):

        response = self.client.post(
            f"/api/rtm-mapping-reviews/{self.mapping_id}",
            json={
                "decision": "confirmed",
                "reviewed_by": "QA Tester",
                "reviewer_comments": "Mapping verified."
            }
        )

        self.assertEqual(response.status_code, 201)

        data = response.json()

        self.assertEqual(data["mapping_id"], self.mapping_id)
        self.assertEqual(data["decision"], "confirmed")
        self.assertEqual(data["reviewed_by"], "QA Tester")
        self.assertIsNotNone(data["review_id"])
        self.assertEqual(self._review_count(), 1)
    def test_review_cannot_be_updated(self):
        response = self.client.post(
            f"/api/rtm-mapping-reviews/{self.mapping_id}",
            json={
                "decision": "confirmed",
                "reviewed_by": "QA Reviewer",
                "reviewer_comments": "Original comment"
            }
        )

        self.assertEqual(response.status_code, 201)

        review_id = response.json()["review_id"]

        with closing(sqlite3.connect(self.database_path)) as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                with conn:
                    conn.execute(
                        """
                        UPDATE rtm_mapping_reviews
                        SET reviewer_comments = ?
                        WHERE id = ?
                        """,
                        ("Modified comment", review_id)
                    )

            review = conn.execute(
                """
                SELECT reviewer_comments
                FROM rtm_mapping_reviews
                WHERE id = ?
                """,
                (review_id,)
            ).fetchone()

        self.assertEqual(review[0], "Original comment")
    def test_review_cannot_be_deleted(self):
        response = self.client.post(
            f"/api/rtm-mapping-reviews/{self.mapping_id}",
            json={
                "decision": "confirmed",
                "reviewed_by": "QA Reviewer",
                "reviewer_comments": "Protected review"
            }
        )

        self.assertEqual(response.status_code, 201)

        review_id = response.json()["review_id"]

        with closing(sqlite3.connect(self.database_path)) as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                with conn:
                    conn.execute(
                        """
                        DELETE FROM rtm_mapping_reviews
                        WHERE id = ?
                        """,
                        (review_id,)
                    )

            review = conn.execute(
                """
                SELECT id
                FROM rtm_mapping_reviews
                WHERE id = ?
                """,
                (review_id,)
            ).fetchone()

        self.assertIsNotNone(review)
    def test_multiple_reviews_preserve_history(self):

        decisions = [
            ("confirmed", "Reviewer 1"),
            ("needs_correction", "Reviewer 2")
        ]

        for decision, reviewer in decisions:

            response = self.client.post(
                f"/api/rtm-mapping-reviews/{self.mapping_id}",
                json={
                    "decision": decision,
                    "reviewed_by": reviewer
                }
            )

            self.assertEqual(response.status_code, 201)

        history = self.client.get(
            f"/api/rtm-mapping-reviews/{self.mapping_id}"
        )

        self.assertEqual(history.status_code, 200)

        reviews = history.json()["reviews"]

        self.assertEqual(len(reviews), 2)
        self.assertEqual(
            reviews[0]["decision"],
            "needs_correction"
        )
        self.assertEqual(
            reviews[1]["decision"],
            "confirmed"
        )

    def test_review_history_newest_first(self):

        for reviewer in ["Reviewer 1", "Reviewer 2"]:

            self.client.post(
                f"/api/rtm-mapping-reviews/{self.mapping_id}",
                json={
                    "decision": "confirmed",
                    "reviewed_by": reviewer
                }
            )

        response = self.client.get(
            f"/api/rtm-mapping-reviews/{self.mapping_id}"
        )

        reviewers = [
            item["reviewed_by"]
            for item in response.json()["reviews"]
        ]

        self.assertEqual(
            reviewers,
            ["Reviewer 2", "Reviewer 1"]
        )

    def test_empty_history_returns_empty_list(self):

        response = self.client.get(
            f"/api/rtm-mapping-reviews/{self.mapping_id}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reviews"], [])

    def test_invalid_decision_rejected(self):

        response = self.client.post(
            f"/api/rtm-mapping-reviews/{self.mapping_id}",
            json={
                "decision": "pending",
                "reviewed_by": "QA Tester"
            }
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self._review_count(), 0)

    def test_missing_reviewer_rejected(self):

        response = self.client.post(
            f"/api/rtm-mapping-reviews/{self.mapping_id}",
            json={
                "decision": "confirmed",
                "reviewed_by": ""
            }
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self._review_count(), 0)

    def test_nonexistent_mapping_rejected(self):

        response = self.client.post(
            "/api/rtm-mapping-reviews/999999",
            json={
                "decision": "confirmed",
                "reviewed_by": "QA Tester"
            }
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(self._review_count(), 0)

    def test_history_for_nonexistent_mapping_rejected(self):

        response = self.client.get(
            "/api/rtm-mapping-reviews/999999"
        )

        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
