
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

import requirement_document_service as service


class TestRequirementDocumentService(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

        self.project_root = self.root / "project"
        self.project_root.mkdir()

        self.doc_dir = self.project_root / "doc"
        self.doc_dir.mkdir()

        self.database_path = self.root / "test.db"

        # Use actual documents already validated by the loader tests.
        original_doc_dir = Path(__file__).resolve().parent.parent / "doc"

        self.doc1 = self.doc_dir / "FRD.md"
        self.doc2 = self.doc_dir / "Requirment.md"

        shutil.copy2(original_doc_dir / "FRD.md", self.doc1)
        shutil.copy2(original_doc_dir / "Requirment.md", self.doc2)

        self._create_test_database()

        self.original_connection = service.get_connection

        @contextmanager
        def temporary_connection():
            conn = sqlite3.connect(self.database_path)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")

            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

        service.get_connection = temporary_connection

        with service.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO projects (name, root_path)
                VALUES (?, ?)
                """,
                ("Test Project", str(self.project_root)),
            )

            self.project_id = conn.execute(
                "SELECT id FROM projects"
            ).fetchone()["id"]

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
                    name TEXT NOT NULL,
                    root_path TEXT NOT NULL
                );

                CREATE TABLE requirement_document_sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    relative_path TEXT NOT NULL,
                    path_identity_sha256 TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    document_format TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    UNIQUE(project_id, path_identity_sha256),
                    FOREIGN KEY(project_id)
                        REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE TABLE requirement_document_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_source_id INTEGER NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    parser_version TEXT NOT NULL,
                    line_count INTEGER NOT NULL DEFAULT 0,
                    extraction_status TEXT NOT NULL DEFAULT 'pending',
                    extraction_summary_json TEXT NOT NULL DEFAULT '{}',
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    extracted_at TEXT NOT NULL,
                    UNIQUE(
                        document_source_id,
                        content_sha256,
                        parser_version
                    ),
                    FOREIGN KEY(document_source_id)
                        REFERENCES requirement_document_sources(id)
                        ON DELETE CASCADE
                );

                CREATE TABLE requirement_extracted_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_version_id INTEGER NOT NULL,
                    item_type TEXT NOT NULL,
                    original_item_id TEXT,
                    title TEXT,
                    description TEXT,
                    section TEXT,
                    source_line_start INTEGER,
                    source_line_end INTEGER,
                    source_evidence TEXT,
                    fields_json TEXT NOT NULL DEFAULT '{}',
                    item_order INTEGER NOT NULL,
                    UNIQUE(document_version_id, item_order),
                    FOREIGN KEY(document_version_id)
                        REFERENCES requirement_document_versions(id)
                        ON DELETE CASCADE
                );

                CREATE TABLE requirement_document_traceability (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_version_id INTEGER NOT NULL,
                    source_line_start INTEGER,
                    source_line_end INTEGER,
                    row_data_json TEXT NOT NULL,
                    requirement_reference TEXT,
                    acceptance_criteria_reference TEXT,
                    test_case_reference TEXT,
                    FOREIGN KEY(document_version_id)
                        REFERENCES requirement_document_versions(id)
                        ON DELETE CASCADE
                );
            """)
        finally:
            conn.close()

    def _counts(self):
        with service.get_connection() as conn:
            return {
                table: conn.execute(
                    f'SELECT COUNT(*) FROM "{table}"'
                ).fetchone()[0]
                for table in [
                    "requirement_document_sources",
                    "requirement_document_versions",
                    "requirement_extracted_items",
                    "requirement_document_traceability",
                ]
            }

    def test_first_ingestion_creates_document_versions(self):
        result = service.ingest_requirement_documents(
            self.project_id,
            [self.doc1, self.doc2],
        )

        counts = self._counts()

        self.assertEqual(result["document_count"], 2)
        self.assertEqual(result["new_versions"], 2)
        self.assertEqual(result["unchanged_documents"], 0)

        self.assertEqual(counts["requirement_document_sources"], 2)
        self.assertEqual(counts["requirement_document_versions"], 2)
        self.assertGreater(counts["requirement_extracted_items"], 0)

    def test_repeated_ingestion_is_idempotent(self):
        service.ingest_requirement_documents(
            self.project_id,
            [self.doc1],
        )

        first_counts = self._counts()

        result = service.ingest_requirement_documents(
            self.project_id,
            [self.doc1],
        )

        second_counts = self._counts()

        self.assertEqual(result["unchanged_documents"], 1)
        self.assertEqual(result["new_versions"], 0)
        self.assertEqual(first_counts, second_counts)

    def test_changed_content_creates_new_version(self):
        service.ingest_requirement_documents(
            self.project_id,
            [self.doc1],
        )

        with self.doc1.open("a", encoding="utf-8") as file:
            file.write("\n<!-- Persistence version test -->\n")

        result = service.ingest_requirement_documents(
            self.project_id,
            [self.doc1],
        )

        counts = self._counts()

        self.assertEqual(result["new_versions"], 1)
        self.assertEqual(counts["requirement_document_sources"], 1)
        self.assertEqual(counts["requirement_document_versions"], 2)

    def test_duplicate_original_ids_remain_document_scoped(self):
        service.ingest_requirement_documents(
            self.project_id,
            [self.doc1, self.doc2],
        )

        with service.get_connection() as conn:
            rows = conn.execute("""
                SELECT s.relative_path, i.original_item_id
                FROM requirement_extracted_items i
                JOIN requirement_document_versions v
                    ON v.id = i.document_version_id
                JOIN requirement_document_sources s
                    ON s.id = v.document_source_id
                WHERE i.original_item_id = 'FR-001'
                ORDER BY s.relative_path
            """).fetchall()

        self.assertEqual(len(rows), 2)
        self.assertNotEqual(
            rows[0]["relative_path"],
            rows[1]["relative_path"],
        )

    def test_document_outside_project_is_rejected(self):
        outside = self.root / "outside.md"
        outside.write_text("# Outside", encoding="utf-8")

        with self.assertRaises(ValueError):
            service.ingest_requirement_documents(
                self.project_id,
                [outside],
            )

        counts = self._counts()

        self.assertEqual(counts["requirement_document_sources"], 0)
        self.assertEqual(counts["requirement_document_versions"], 0)

    def test_missing_project_is_rejected(self):
        with self.assertRaises(ValueError):
            service.ingest_requirement_documents(
                99999,
                [self.doc1],
            )

        self.assertEqual(
            self._counts()["requirement_document_sources"],
            0,
        )

    def test_failed_persistence_rolls_back_all_records(self):
        with service.get_connection() as conn:
            conn.execute("""
                CREATE TRIGGER reject_test_item
                BEFORE INSERT ON requirement_extracted_items
                BEGIN
                    SELECT RAISE(ABORT, 'Test rollback');
                END;
            """)

        with self.assertRaises(sqlite3.IntegrityError):
            service.ingest_requirement_documents(
                self.project_id,
                [self.doc1],
            )

        counts = self._counts()

        self.assertEqual(counts["requirement_document_sources"], 0)
        self.assertEqual(counts["requirement_document_versions"], 0)
        self.assertEqual(counts["requirement_extracted_items"], 0)

    def test_invalid_project_id_is_rejected(self):
        with self.assertRaises(ValueError):
            service.ingest_requirement_documents(
                0,
                [self.doc1],
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
