
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

import requirement_rtm_import_router as router_module


class TestRequirementRTMImportIntegration(unittest.TestCase):

    def setUp(self):
        # Reuse the already-tested temporary database fixture.
        from test_requirement_rtm_import_service import (
            TestRequirementRTMImportService,
        )

        self.fixture = TestRequirementRTMImportService()
        self.fixture.setUp()

        self.project_id = self.fixture.project_id

        self.app = FastAPI()
        self.app.include_router(router_module.router)
        self.client = TestClient(self.app)

        self.project_patch = patch(
            "requirement_rtm_import_router.get_project",
            return_value={
                "id": self.project_id,
                "name": "Test Project",
            },
        )
        self.project_patch.start()

    def tearDown(self):
        self.project_patch.stop()
        self.client.close()
        self.fixture.tearDown()

    def _import_url(self, item_id):
        return (
            f"/api/requirement-rtm-import/{self.project_id}"
            f"/items/{item_id}"
        )

    def test_approved_requirement_flows_through_api_to_database(self):
        item_id = self.fixture._add_item(
            "user_story",
            "US-API-001",
            "API integration login requirement",
            fields={"priority": "high"},
        )

        response = self.client.post(self._import_url(item_id))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["result"]["status"],
            "imported",
        )

        # Verify the actual RTM requirement was inserted.
        with self.fixture._connection() as conn:
            requirement = conn.execute(
                """
                SELECT *
                FROM requirements
                WHERE project = ? AND requirement_key = ?
                """,
                ("Test Project", "US-API-001"),
            ).fetchone()

            audit = conn.execute(
                """
                SELECT *
                FROM requirement_rtm_import_records
                WHERE extracted_item_id = ?
                """,
                (item_id,),
            ).fetchone()

        self.assertIsNotNone(requirement)
        self.assertEqual(requirement["title"],
                         "API integration login requirement")
        self.assertEqual(requirement["priority"], "high")

        # Verify import audit and source traceability.
        self.assertIsNotNone(audit)
        self.assertEqual(audit["original_item_id"], "US-API-001")
        self.assertEqual(audit["project_id"], self.project_id)
        self.assertEqual(audit["destination_table"], "requirements")
        self.assertEqual(audit["destination_record_id"], requirement["id"])

    def test_approved_test_case_flows_through_api_to_database(self):
        item_id = self.fixture._add_item(
            "test_case",
            "UQA-TC-API-001",
            "Verify API integration login",
            fields={
                "type": "integration",
                "test steps": "Send login request",
                "expected result": "Successful response",
            },
        )

        response = self.client.post(self._import_url(item_id))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["result"]["destination_table"],
            "rtm_test_cases",
        )

        with self.fixture._connection() as conn:
            test_case = conn.execute(
                """
                SELECT *
                FROM rtm_test_cases
                WHERE project = ? AND test_case_key = ?
                """,
                ("Test Project", "UQA-TC-API-001"),
            ).fetchone()

            audit = conn.execute(
                """
                SELECT *
                FROM requirement_rtm_import_records
                WHERE extracted_item_id = ?
                """,
                (item_id,),
            ).fetchone()

        self.assertIsNotNone(test_case)
        self.assertEqual(
            test_case["expected_result"],
            "Successful response",
        )
        self.assertEqual(test_case["scenario_type"], "integration")
        self.assertIsNotNone(audit)
        self.assertEqual(audit["destination_table"], "rtm_test_cases")

    def test_repeated_api_import_does_not_create_duplicate(self):
        item_id = self.fixture._add_item(
            "user_story",
            "US-API-002",
            "Duplicate protection requirement",
        )

        first_response = self.client.post(self._import_url(item_id))
        second_response = self.client.post(self._import_url(item_id))

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)

        self.assertEqual(
            first_response.json()["result"]["status"],
            "imported",
        )
        self.assertEqual(
            second_response.json()["result"]["status"],
            "already_imported",
        )

        self.assertEqual(self.fixture._count("requirements"), 1)
        self.assertEqual(
            self.fixture._count("requirement_rtm_import_records"),
            1,
        )

    def test_pending_item_is_rejected_without_database_insert(self):
        item_id = self.fixture._add_item(
            "user_story",
            "US-API-003",
            "Pending requirement",
            status="pending",
        )

        response = self.client.post(self._import_url(item_id))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.fixture._count("requirements"), 0)

        # Failed import must not create an audit record.
        with self.fixture._connection() as conn:
            audit_table = conn.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                  AND name = 'requirement_rtm_import_records'
                """
            ).fetchone()

            audit_count = 0

            if audit_table:
                audit_count = conn.execute(
                    """
                    SELECT COUNT(*)
                    FROM requirement_rtm_import_records
                    """
                ).fetchone()[0]

        self.assertEqual(audit_count, 0)

    def test_rejected_item_is_rejected_without_database_insert(self):
        item_id = self.fixture._add_item(
            "user_story",
            "US-API-004",
            "Rejected requirement",
            status="rejected",
        )

        response = self.client.post(self._import_url(item_id))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.fixture._count("requirements"), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
