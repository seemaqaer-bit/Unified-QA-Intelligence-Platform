
import sqlite3
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch
from contextlib import contextmanager

from fastapi import FastAPI
from fastapi.testclient import TestClient

import requirement_rtm_import_router as router_module

from requirement_rtm_import_service import (
    ImportNotFoundError,
    ImportConflictError,
    ImportValidationError,
)


class TestRequirementRTMImportAPI(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "history.db"

        self.app = FastAPI()
        self.app.include_router(router_module.router)
        self.client = TestClient(self.app)

        self.project_id = 1
        self.extracted_item_id = 10

        self.mock_get_project = patch(
            "requirement_rtm_import_router.get_project",
            return_value={
                "id": self.project_id,
                "name": "Test Project",
            },
        )
        self.mock_import = patch(
            "requirement_rtm_import_router.import_approved_item"
        )
        self.mock_get_connection = patch(
            "requirement_rtm_import_router.get_connection",
            side_effect=self._get_history_connection,
        )

        self.get_project_mock = self.mock_get_project.start()
        self.import_mock = self.mock_import.start()
        self.get_connection_mock = self.mock_get_connection.start()

        self.import_mock.return_value = {
            "status": "imported",
            "extracted_item_id": self.extracted_item_id,
            "destination_table": "requirements",
            "destination_record_id": 101,
        }

    def tearDown(self):
        self.mock_get_project.stop()
        self.mock_import.stop()
        self.mock_get_connection.stop()

        self.client.close()
        self.temp_dir.cleanup()

    def _get_history_connection(self):
        conn = sqlite3.connect(self.database_path)
        conn.row_factory = sqlite3.Row
        return conn
    def _get_history_connection(self):
        conn = sqlite3.connect(self.database_path)
        conn.row_factory = sqlite3.Row
        return conn
    @contextmanager
    def _history_connection(self):
        conn = self._get_history_connection()

        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _create_history_table(self):
        with self._history_connection() as conn:
            conn.execute("""
                CREATE TABLE requirement_rtm_import_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    extracted_item_id INTEGER NOT NULL,
                    review_id INTEGER,
                    document_source_id INTEGER,
                    document_version_id INTEGER,
                    original_item_id TEXT,
                    item_type TEXT NOT NULL,
                    destination_table TEXT NOT NULL,
                    destination_record_id INTEGER NOT NULL,
                    imported_by TEXT,
                    imported_at TEXT
                )
            """)

    def _add_history_record(
        self,
        extracted_item_id,
        item_type,
        original_item_id,
    ):
        with self._history_connection() as conn:
            conn.execute("""
                INSERT INTO requirement_rtm_import_records (
                    project_id,
                    extracted_item_id,
                    review_id,
                    document_source_id,
                    document_version_id,
                    original_item_id,
                    item_type,
                    destination_table,
                    destination_record_id,
                    imported_by,
                    imported_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (
                self.project_id,
                extracted_item_id,
                1,
                1,
                1,
                original_item_id,
                item_type,
                "requirements" if item_type != "test_case"
                else "rtm_test_cases",
                100 + extracted_item_id,
                "tester",
            ))

    def test_successful_requirement_import(self):
        response = self.client.post(
            f"/api/requirement-rtm-import/{self.project_id}"
            f"/items/{self.extracted_item_id}"
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(
            data["message"],
            "Requirement item imported successfully.",
        )
        self.assertEqual(data["result"]["status"], "imported")
        self.assertEqual(
            data["result"]["destination_table"],
            "requirements",
        )

        self.import_mock.assert_called_once_with(
            project_id=self.project_id,
            extracted_item_id=self.extracted_item_id,
            imported_by=None,
        )

    def test_successful_import_with_imported_by(self):
        response = self.client.post(
            f"/api/requirement-rtm-import/{self.project_id}"
            f"/items/{self.extracted_item_id}?imported_by=seema"
        )

        self.assertEqual(response.status_code, 200)

        self.import_mock.assert_called_once_with(
            project_id=self.project_id,
            extracted_item_id=self.extracted_item_id,
            imported_by="seema",
        )

    def test_already_imported_item(self):
        self.import_mock.return_value = {
            "status": "already_imported",
            "extracted_item_id": self.extracted_item_id,
            "destination_table": "requirements",
            "destination_record_id": 101,
        }

        response = self.client.post(
            f"/api/requirement-rtm-import/{self.project_id}"
            f"/items/{self.extracted_item_id}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["message"],
            "Requirement item was already imported.",
        )
        self.assertEqual(
            response.json()["result"]["status"],
            "already_imported",
        )

    def test_pending_item_returns_400(self):
        self.import_mock.side_effect = ImportValidationError(
            "Only approved items can be imported."
        )

        response = self.client.post(
            f"/api/requirement-rtm-import/{self.project_id}"
            f"/items/{self.extracted_item_id}"
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("approved", response.json()["detail"])

    def test_rejected_item_returns_400(self):
        self.import_mock.side_effect = ImportValidationError(
            "Rejected items cannot be imported."
        )

        response = self.client.post(
            f"/api/requirement-rtm-import/{self.project_id}"
            f"/items/{self.extracted_item_id}"
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Rejected", response.json()["detail"])

    def test_missing_item_returns_404(self):
        self.import_mock.side_effect = ImportNotFoundError(
            "Extracted item not found."
        )

        response = self.client.post(
            f"/api/requirement-rtm-import/{self.project_id}"
            f"/items/999"
        )

        self.assertEqual(response.status_code, 404)
        self.assertIn("not found", response.json()["detail"])

    def test_import_conflict_returns_409(self):
        self.import_mock.side_effect = ImportConflictError(
            "Requirement key already exists."
        )

        response = self.client.post(
            f"/api/requirement-rtm-import/{self.project_id}"
            f"/items/{self.extracted_item_id}"
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn("already exists", response.json()["detail"])

    def test_invalid_project_returns_404(self):
        self.get_project_mock.return_value = None

        response = self.client.post(
            "/api/requirement-rtm-import/999/items/10"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json()["detail"],
            "Registered project not found.",
        )

        self.import_mock.assert_not_called()

    def test_import_history_returns_empty_when_table_missing(self):
        response = self.client.get(
            f"/api/requirement-rtm-import/{self.project_id}"
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(data["project_id"], self.project_id)
        self.assertEqual(data["total_items"], 0)
        self.assertEqual(data["items"], [])

    def test_import_history_returns_records(self):
        self._create_history_table()

        self._add_history_record(10, "user_story", "US-001")
        self._add_history_record(11, "test_case", "UQA-TC-001")
        self._add_history_record(12, "user_story", "US-002")

        response = self.client.get(
            f"/api/requirement-rtm-import/{self.project_id}"
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(data["total_items"], 3)
        self.assertEqual(len(data["items"]), 3)

        # Newest record should appear first.
        self.assertEqual(
            data["items"][0]["original_item_id"],
            "US-002",
        )

    def test_import_history_pagination(self):
        self._create_history_table()

        self._add_history_record(10, "user_story", "US-001")
        self._add_history_record(11, "test_case", "UQA-TC-001")
        self._add_history_record(12, "user_story", "US-002")

        response = self.client.get(
            f"/api/requirement-rtm-import/{self.project_id}"
            "?limit=1&offset=1"
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(data["total_items"], 3)
        self.assertEqual(data["limit"], 1)
        self.assertEqual(data["offset"], 1)
        self.assertEqual(len(data["items"]), 1)

        self.assertEqual(
            data["items"][0]["original_item_id"],
            "UQA-TC-001",
        )

    def test_import_history_item_type_filter(self):
        self._create_history_table()

        self._add_history_record(10, "user_story", "US-001")
        self._add_history_record(11, "test_case", "UQA-TC-001")
        self._add_history_record(12, "user_story", "US-002")

        response = self.client.get(
            f"/api/requirement-rtm-import/{self.project_id}"
            "?item_type=test_case"
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(data["total_items"], 1)
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["items"][0]["item_type"], "test_case")

    def test_invalid_limit_returns_422(self):
        response = self.client.get(
            f"/api/requirement-rtm-import/{self.project_id}?limit=0"
        )

        self.assertEqual(response.status_code, 422)

    def test_limit_above_maximum_returns_422(self):
        response = self.client.get(
            f"/api/requirement-rtm-import/{self.project_id}?limit=501"
        )

        self.assertEqual(response.status_code, 422)

    def test_negative_offset_returns_422(self):
        response = self.client.get(
            f"/api/requirement-rtm-import/{self.project_id}?offset=-1"
        )

        self.assertEqual(response.status_code, 422)

    def test_empty_imported_by_returns_422(self):
        response = self.client.post(
            f"/api/requirement-rtm-import/{self.project_id}"
            f"/items/{self.extracted_item_id}?imported_by="
        )

        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main(verbosity=2)
