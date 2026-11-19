
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import requirement_rtm_import_service as service
from contextlib import contextmanager


class TestRequirementRTMImportService(unittest.TestCase):

    @contextmanager
    def _connection(self):
        conn = service.get_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "test.db"

        self._create_test_database()

        self.original_connection = service.get_connection

        def temporary_connection():
            conn = sqlite3.connect(self.database_path)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            return conn

        service.get_connection = temporary_connection

        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO projects (name)
                VALUES (?)
                """,
                ("Test Project",),
            )
            self.project_id = conn.execute(
                "SELECT id FROM projects"
            ).fetchone()["id"]

            conn.commit()

        self.source_id, self.version_id = self._create_document_source()

    def tearDown(self):
        service.get_connection = self.original_connection
        self.temp_dir.cleanup()

    def _create_test_database(self):
        conn = sqlite3.connect(self.database_path)

        try:
            conn.executescript("""
                PRAGMA foreign_keys = ON;

                CREATE TABLE projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL
                );

                CREATE TABLE requirement_document_sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    relative_path TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES projects(id)
                );

                CREATE TABLE requirement_document_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_source_id INTEGER NOT NULL,
                    FOREIGN KEY(document_source_id)
                        REFERENCES requirement_document_sources(id)
                );

                CREATE TABLE requirement_extracted_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_version_id INTEGER NOT NULL,
                    item_type TEXT NOT NULL,
                    original_item_id TEXT,
                    title TEXT,
                    description TEXT,
                    fields_json TEXT NOT NULL DEFAULT '{}',
                    source_evidence TEXT,
                    item_order INTEGER NOT NULL,
                    FOREIGN KEY(document_version_id)
                        REFERENCES requirement_document_versions(id)
                );

                CREATE TABLE requirement_item_reviews (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    extracted_item_id INTEGER NOT NULL UNIQUE,
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK(status IN ('pending', 'approved', 'rejected')),
                    edited_title TEXT,
                    edited_description TEXT,
                    edited_fields_json TEXT,
                    reviewed_by TEXT,
                    reviewed_at TEXT,
                    FOREIGN KEY(extracted_item_id)
                        REFERENCES requirement_extracted_items(id)
                );

                CREATE TABLE requirement_document_traceability (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_version_id INTEGER NOT NULL,
                    row_data_json TEXT NOT NULL DEFAULT '{}',
                    requirement_reference TEXT,
                    acceptance_criteria_reference TEXT,
                    test_case_reference TEXT,
                    FOREIGN KEY(document_version_id)
                        REFERENCES requirement_document_versions(id)
                );

                CREATE TABLE requirements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project TEXT NOT NULL,
                    requirement_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT,
                    requirement_type TEXT NOT NULL DEFAULT 'user_story',
                    priority TEXT NOT NULL DEFAULT 'medium',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(project, requirement_key)
                );

                CREATE TABLE acceptance_criteria (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    requirement_id INTEGER NOT NULL,
                    criterion_key TEXT NOT NULL,
                    description TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(requirement_id)
                        REFERENCES requirements(id) ON DELETE CASCADE,
                    UNIQUE(requirement_id, criterion_key)
                );

                CREATE TABLE rtm_test_cases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project TEXT NOT NULL,
                    test_case_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    scenario_type TEXT NOT NULL DEFAULT 'positive',
                    steps TEXT,
                    expected_result TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(project, test_case_key)
                );

                CREATE TABLE requirement_test_case_map (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    requirement_id INTEGER NOT NULL,
                    acceptance_criteria_id INTEGER,
                    test_case_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(requirement_id)
                        REFERENCES requirements(id) ON DELETE CASCADE,
                    FOREIGN KEY(acceptance_criteria_id)
                        REFERENCES acceptance_criteria(id) ON DELETE CASCADE,
                    FOREIGN KEY(test_case_id)
                        REFERENCES rtm_test_cases(id) ON DELETE CASCADE,
                    UNIQUE(
                        requirement_id,
                        acceptance_criteria_id,
                        test_case_id
                    )
                );
            """)
        finally:
            conn.close()

    def _create_document_source(self):
        with self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO requirement_document_sources (
                    project_id, relative_path
                )
                VALUES (?, ?)
                """,
                (self.project_id, "doc/FRD.md"),
            )
            source_id = cursor.lastrowid

            cursor = conn.execute(
                """
                INSERT INTO requirement_document_versions (
                    document_source_id
                )
                VALUES (?)
                """,
                (source_id,),
            )
            version_id = cursor.lastrowid

            conn.commit()

        return source_id, version_id

    def _add_item(
        self,
        item_type,
        original_id,
        title,
        fields=None,
        status="approved",
        reviewed_by="tester",
        item_order=1,
    ):
        with self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO requirement_extracted_items (
                    document_version_id,
                    item_type,
                    original_item_id,
                    title,
                    description,
                    fields_json,
                    source_evidence,
                    item_order
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.version_id,
                    item_type,
                    original_id,
                    title,
                    "Original description",
                    json.dumps(fields or {}),
                    "Source evidence",
                    item_order,
                ),
            )
            extracted_id = cursor.lastrowid

            conn.execute(
                """
                INSERT INTO requirement_item_reviews (
                    extracted_item_id,
                    status,
                    reviewed_by,
                    reviewed_at
                )
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (extracted_id, status, reviewed_by),
            )

            conn.commit()

        return extracted_id

    def _count(self, table):
        with self._connection() as conn:
            return conn.execute(
                f'SELECT COUNT(*) FROM "{table}"'
            ).fetchone()[0]

    def test_pending_item_is_not_imported(self):
        item_id = self._add_item(
            "user_story", "US-001", "Login story",
            status="pending",
        )

        with self.assertRaises(service.ImportValidationError):
            service.import_approved_item(self.project_id, item_id)

        self.assertEqual(self._count("requirements"), 0)

    def test_rejected_item_is_not_imported(self):
        item_id = self._add_item(
            "user_story", "US-002", "Rejected story",
            status="rejected",
        )

        with self.assertRaises(service.ImportValidationError):
            service.import_approved_item(self.project_id, item_id)

        self.assertEqual(self._count("requirements"), 0)

    def test_approved_requirement_is_imported(self):
        item_id = self._add_item(
            "user_story",
            "US-003",
            "User login",
            fields={"priority": "high"},
        )

        result = service.import_approved_item(
            self.project_id, item_id
        )

        self.assertEqual(result["status"], "imported")
        self.assertEqual(result["destination_table"], "requirements")
        self.assertEqual(self._count("requirements"), 1)
        self.assertEqual(self._count("requirement_rtm_import_records"), 1)

        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM requirements WHERE requirement_key = ?",
                ("US-003",),
            ).fetchone()

        self.assertEqual(row["project"], "Test Project")
        self.assertEqual(row["requirement_type"], "user_story")
        self.assertEqual(row["priority"], "high")

    def test_approved_test_case_is_imported(self):
        item_id = self._add_item(
            "test_case",
            "UQA-TC-001",
            "Verify valid login",
            fields={
                "type": "positive",
                "test steps": "Open login page; enter credentials",
                "expected result": "User logs in successfully",
            },
        )

        result = service.import_approved_item(
            self.project_id, item_id
        )

        self.assertEqual(result["status"], "imported")
        self.assertEqual(result["destination_table"], "rtm_test_cases")
        self.assertEqual(self._count("rtm_test_cases"), 1)

        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM rtm_test_cases
                WHERE test_case_key = ?
                """,
                ("UQA-TC-001",),
            ).fetchone()

        self.assertEqual(row["scenario_type"], "positive")
        self.assertIn("login page", row["steps"])
        self.assertEqual(
            row["expected_result"],
            "User logs in successfully",
        )

    def test_repeated_import_is_idempotent(self):
        item_id = self._add_item(
            "user_story", "US-004", "Profile story"
        )

        first = service.import_approved_item(
            self.project_id, item_id
        )
        second = service.import_approved_item(
            self.project_id, item_id
        )

        self.assertEqual(first["status"], "imported")
        self.assertEqual(second["status"], "already_imported")
        self.assertEqual(self._count("requirements"), 1)
        self.assertEqual(self._count("requirement_rtm_import_records"), 1)

    def test_missing_original_id_is_rejected(self):
        item_id = self._add_item(
            "user_story", None, "Story without source ID"
        )

        with self.assertRaises(service.ImportValidationError):
            service.import_approved_item(self.project_id, item_id)

        self.assertEqual(self._count("requirements"), 0)

    def test_requirement_key_collision_does_not_modify_existing_row(self):
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO requirements (
                    project, requirement_key, title
                )
                VALUES (?, ?, ?)
                """,
                ("Test Project", "US-005", "Existing requirement"),
            )
            conn.commit()

        item_id = self._add_item(
            "user_story", "US-005", "New requirement title"
        )

        with self.assertRaises(service.ImportConflictError):
            service.import_approved_item(self.project_id, item_id)

        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT title FROM requirements
                WHERE project = ? AND requirement_key = ?
                """,
                ("Test Project", "US-005"),
            ).fetchone()

        self.assertEqual(row["title"], "Existing requirement")

        with self._connection() as conn:
            audit_table = conn.execute("""
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                  AND name = 'requirement_rtm_import_records'
            """).fetchone()

            audit_count = 0

            if audit_table:
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM requirement_rtm_import_records"
                ).fetchone()[0]

        self.assertEqual(audit_count, 0)

    def test_database_failure_rolls_back_requirement_and_audit(self):
        item_id = self._add_item(
            "user_story",
            "US-006",
            "Rollback test",
        )

        with self._connection() as conn:
            conn.execute("""
                CREATE TRIGGER fail_requirement_insert
                BEFORE INSERT ON requirements
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Simulated requirement insert failure'
                    );
                END;
            """)

        with self.assertRaises(sqlite3.IntegrityError):
            service.import_approved_item(
                self.project_id,
                item_id,
            )

        with self._connection() as conn:
            requirement_count = conn.execute(
                "SELECT COUNT(*) FROM requirements"
            ).fetchone()[0]

            audit_table = conn.execute("""
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                  AND name = 'requirement_rtm_import_records'
            """).fetchone()

        self.assertEqual(requirement_count, 0)
        self.assertIsNone(audit_table)

    def test_explicit_traceability_creates_mapping_after_both_imports(self):
        requirement_id = self._add_item(
            "functional_requirement",
            "FR-001",
            "Common adapter interface",
            fields={"priority": "high"},
            item_order=1,
        )

        test_case_id = self._add_item(
            "test_case",
            "UQA-TC-001",
            "Verify adapter interface",
            fields={"type": "integration"},
            item_order=2,
        )

        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO requirement_document_traceability (
                    document_version_id,
                    row_data_json,
                    requirement_reference,
                    test_case_reference
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    self.version_id,
                    json.dumps({
                        "referenced_ids": ["FR-001", "UQA-TC-001"]
                    }),
                    "FR-001",
                    "UQA-TC-001",
                ),
            )
            conn.commit()

        first = service.import_approved_item(
            self.project_id, requirement_id
        )
        self.assertEqual(first["mappings"]["created"], 0)

        second = service.import_approved_item(
            self.project_id, test_case_id
        )
        self.assertEqual(second["mappings"]["created"], 1)

        self.assertEqual(self._count("requirement_test_case_map"), 1)

        with self._connection() as conn:
            mapping = conn.execute(
                "SELECT * FROM requirement_test_case_map"
            ).fetchone()

        self.assertIsNone(mapping["acceptance_criteria_id"])
    
    def test_ambiguous_requirement_reference_is_not_mapped(self):
        first_requirement = self._add_item(
            "functional_requirement",
            "FR-010",
            "First matching requirement",
            item_order=1,
        )

        self._add_item(
            "functional_requirement",
            "FR-010",
            "Second matching requirement",
            item_order=2,
        )

        test_case = self._add_item(
            "test_case",
            "UQA-TC-010",
            "Related test",
            item_order=3,
        )

        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO requirement_document_traceability (
                    document_version_id,
                    row_data_json,
                    requirement_reference,
                    test_case_reference
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    self.version_id,
                    json.dumps({
                        "referenced_ids": ["FR-010", "UQA-TC-010"]
                    }),
                    "FR-010",
                    "UQA-TC-010",
                ),
            )
            conn.commit()

        service.import_approved_item(
            self.project_id, first_requirement
        )
        service.import_approved_item(
            self.project_id, test_case
        )

        self.assertEqual(self._count("requirement_test_case_map"), 0)

    def test_explicit_acceptance_criteria_reference_creates_criterion_mapping(self):
        requirement_item_id = self._add_item(
            "user_story",
            "US-020",
            "User can save a profile",
            fields={
                "body": (
                    "**Acceptance Criteria**\n"
                    "- User can save the profile successfully.\n"
                )
            },
            item_order=1,
        )

        test_case_item_id = self._add_item(
            "test_case",
            "UQA-TC-020",
            "Verify profile save",
            fields={"type": "functional"},
            item_order=2,
        )

        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO requirement_document_traceability (
                    document_version_id,
                    row_data_json,
                    requirement_reference,
                    acceptance_criteria_reference,
                    test_case_reference
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    self.version_id,
                    json.dumps({
                        "referenced_ids": [
                            "US-020",
                            "US-020-AC-01",
                            "UQA-TC-020",
                        ]
                    }),
                    "US-020",
                    "US-020-AC-01",
                    "UQA-TC-020",
                ),
            )
            conn.commit()

        service.import_approved_item(
            self.project_id,
            requirement_item_id,
        )

        service.import_approved_item(
            self.project_id,
            test_case_item_id,
        )

        with self._connection() as conn:
            mapping = conn.execute(
                """
                SELECT
                    m.requirement_id,
                    m.acceptance_criteria_id,
                    m.test_case_id,
                    ac.criterion_key
                FROM requirement_test_case_map m
                LEFT JOIN acceptance_criteria ac
                    ON ac.id = m.acceptance_criteria_id
                """
            ).fetchone()

        self.assertIsNotNone(mapping)
        self.assertIsNotNone(mapping["acceptance_criteria_id"])
        self.assertEqual(
            mapping["criterion_key"],
            "US-020-AC-01",
        )

if __name__ == "__main__":
    unittest.main(verbosity=2)

