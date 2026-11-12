import sqlite3
import tempfile
import unittest

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from contextlib import closing

from fastapi.testclient import TestClient

from main import app


class TestFailureAnalyticsAPI(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = (
            Path(self.temp_dir.name) / "test_failure_analytics.db"
        )

        self._create_test_database()

        self.connection_patch = patch(
            "main.get_connection",
            side_effect=self._get_connection
        )
        self.connection_patch.start()

        self.client = TestClient(app)
        self._insert_test_data()

    def _create_test_database(self):
        with closing(sqlite3.connect(self.database_path)) as conn:
            with conn:
                conn.execute("""
                CREATE TABLE test_runs (
                    id INTEGER PRIMARY KEY,
                    project TEXT,
                    run_id TEXT,
                    framework TEXT,
                    created_at TEXT
                )
            """)

            conn.execute("""
                CREATE TABLE test_results (
                    id INTEGER PRIMARY KEY,
                    run_db_id INTEGER,
                    test_id TEXT,
                    name TEXT,
                    status TEXT,
                    duration_ms INTEGER,
                    retry_count INTEGER,
                    failure_category TEXT,
                    rtm_test_case_key TEXT,
                    error_message TEXT,
                    stack_trace TEXT
                )
            """)

    @contextmanager
    def _get_connection(self):
        conn = sqlite3.connect(self.database_path)
        conn.row_factory = sqlite3.Row

        try:
            yield conn
        finally:
            conn.close()

    
    def _insert_test_data(self):
        with closing(sqlite3.connect(self.database_path)) as conn:
            with conn:
                runs = [
                    (1, "QA Project", "RUN-001", "playwright",
                     "2026-11-10 10:00:00"),
                    (2, "QA Project", "RUN-002", "Playwright",
                     "2026-11-11 10:00:00"),
                ]

                conn.executemany("""
                    INSERT INTO test_runs
                    (id, project, run_id, framework, created_at)
                    VALUES (?, ?, ?, ?, ?)
                """, runs)

                results = [
                    (
                        1, 1, "TC-LOGIN", "Login test",
                        "failed", 500, 0, "assertion", None,
                        "AssertionError: expected 2 received 1", ""
                    ),
                    (
                        2, 2, "TC-LOGIN", "Login test",
                        "failed", 600, 1, "assertion", None,
                        "AssertionError: expected 2 received 1", ""
                    ),
                ]

                conn.executemany("""
                    INSERT INTO test_results (
                        id, run_db_id, test_id, name, status,
                        duration_ms, retry_count, failure_category,
                        rtm_test_case_key, error_message, stack_trace
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, results)


    def test_framework_names_are_normalized(self):
        response = self.client.get("/api/failure-analytics")

        self.assertEqual(response.status_code, 200)

        frameworks = response.json()["framework_distribution"]

        self.assertEqual(
            frameworks,
            [{"framework": "playwright", "total": 2}]
        )

    def test_retry_candidate_includes_complete_execution_history(self):
        response = self.client.get("/api/failure-analytics")

        self.assertEqual(response.status_code, 200)

        data = response.json()
        candidates = data["retry_candidates"]

        self.assertEqual(data["retry_candidates_count"], 1)

        candidate = candidates[0]

        self.assertEqual(candidate["execution_count"], 2)
        self.assertEqual(candidate["total_retry_count"], 1)
        self.assertEqual(len(candidate["execution_history"]), 2)
    def test_project_filter(self):
        response = self.client.get(
            "/api/failure-analytics",
            params={"project": "QA Project"}
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertEqual(data["status_distribution"]["failed"], 2)

        response = self.client.get(
            "/api/failure-analytics",
            params={"project": "Other Project"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status_distribution"], {})
    def test_framework_filter(self):
        response = self.client.get(
            "/api/failure-analytics",
            params={"framework": "PLAYWRIGHT"}
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertEqual(data["status_distribution"]["failed"], 2)
        self.assertEqual(
            data["framework_distribution"],
            [{"framework": "playwright", "total": 2}]
        )

        response = self.client.get(
            "/api/failure-analytics",
            params={"framework": "selenium"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status_distribution"], {})

    def test_invalid_date_range_returns_400(self):
        response = self.client.get(
            "/api/failure-analytics",
            params={
                "start_date": "2026-11-12",
                "end_date": "2026-11-10"
            }
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["detail"],
            "Start date cannot be later than end date."
        )

    def test_date_range_filter(self):
        response = self.client.get(
            "/api/failure-analytics",
            params={
                "start_date": "2026-11-11",
                "end_date": "2026-11-11"
            }
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(data["status_distribution"]["failed"], 1)
        self.assertEqual(data["retry_candidates_count"], 1)

        candidate = data["retry_candidates"][0]
        self.assertEqual(candidate["execution_count"], 1)
        self.assertEqual(len(candidate["execution_history"]), 1)
    
    def tearDown(self):
        if hasattr(self, "client"):
            self.client.close()

        if hasattr(self, "connection_patch"):
            self.connection_patch.stop()

        self.temp_dir.cleanup()


if __name__ == "__main__":
    unittest.main()
