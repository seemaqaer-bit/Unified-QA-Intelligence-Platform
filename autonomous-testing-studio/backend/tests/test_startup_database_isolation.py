import sqlite3

import pytest
from fastapi.testclient import TestClient

import backend.database as database
import backend.main as main
import backend.migrate_requirement_reviews as requirement_reviews
import backend.migrate_test_case_reviews as test_case_reviews
import backend.migrate_test_case_review_history as review_history
import backend.migrate_test_case_traceability as traceability
import backend.migrate_javascript_scripts as javascript_scripts
import backend.migrate_javascript_execution_metadata as javascript_metadata
import backend.migrate_user_authentication as user_authentication
import backend.migrate_login_rate_limits as login_rate_limits

EXPECTED_VERSIONS = [
    "001",
    "002",
    "003",
    "004",
    "005",
    "006",
    "007",
    "008",
    "009",
    "010",
    "011",
    "012",
]


@pytest.fixture
def isolated_application_database(monkeypatch, tmp_path):
    test_db_path = tmp_path / "autonomous_testing_studio_test.db"
    test_backup_path = (
        tmp_path / "autonomous_testing_studio_test_backup.db"
    )

    # Redirect the shared database connection.
    monkeypatch.setattr(database, "DB_PATH", test_db_path)

    # Redirect migrations that open SQLite connections directly.
    migration_modules = [
        requirement_reviews,
        test_case_reviews,
        review_history,
        traceability,
        javascript_scripts,
        javascript_metadata,
    ]

    for module in migration_modules:
        monkeypatch.setattr(module, "DB_PATH", test_db_path)

    # Prevent the metadata migration from touching the real backup.
    monkeypatch.setattr(
        javascript_metadata,
        "BACKUP_PATH",
        test_backup_path,
    )

    assert database.DB_PATH == test_db_path

    for module in migration_modules:
        assert module.DB_PATH == test_db_path

    assert javascript_metadata.BACKUP_PATH == test_backup_path

    return test_db_path, test_backup_path


def read_migration_versions(db_path):
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            """
            SELECT version
            FROM schema_migrations
            ORDER BY version
            """
        ).fetchall()


def test_application_startup_uses_isolated_database(
    isolated_application_database,
):
    test_db_path, test_backup_path = isolated_application_database

    # First application startup: initialize schema and run migrations.
    with TestClient(main.app):
        assert test_db_path.exists()

    first_versions = read_migration_versions(test_db_path)

    assert [row[0] for row in first_versions] == EXPECTED_VERSIONS
    assert test_backup_path.exists()

    with sqlite3.connect(test_db_path) as conn:
        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        assert integrity == "ok"

        expected_tables = {
            "schema_migrations",
            "projects",
            "extracted_requirements",
            "acceptance_criteria",
            "test_cases",
            "requirement_reviews",
            "test_case_reviews",
            "project_test_authorizations",
            "javascript_test_scripts",
            "javascript_execution_metadata",
            "users",
            "user_sessions",
            "project_memberships",
            "user_invitations",
            "security_audit_events",
            "login_rate_limit_attempts",
        }

        actual_tables = {
            row[0]
            for row in conn.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            ).fetchall()
        }


        assert expected_tables.issubset(actual_tables)

        # Scenario identity migration must add the nullable column.
        test_case_columns = {
            row[1]
            for row in conn.execute(
                "PRAGMA table_info(test_cases)"
            ).fetchall()
        }
        assert "scenario_key" in test_case_columns

        # Verify the unique partial index and its exact scope.
        scenario_index = conn.execute(
            """
            SELECT sql
            FROM sqlite_master
            WHERE type = 'index'
              AND name = 'idx_test_cases_scenario_identity'
            """
        ).fetchone()

        assert scenario_index is not None
        assert "UNIQUE INDEX" in scenario_index[0].upper()
        assert "WHERE SCENARIO_KEY IS NOT NULL" in scenario_index[0].upper()

        index_columns = [
            row[2]
            for row in conn.execute(
                "PRAGMA index_info(idx_test_cases_scenario_identity)"
            ).fetchall()
        ]

        assert index_columns == [
            "project_id",
            "requirement_id",
            "acceptance_criterion_id",
            "scenario_key",
        ]

    # Second application startup: all migrations should be skipped.
    with TestClient(main.app):
        second_versions = read_migration_versions(test_db_path)

    assert second_versions == first_versions
    assert [row[0] for row in second_versions] == EXPECTED_VERSIONS

    assert test_backup_path.exists()
