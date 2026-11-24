
from backend.database import init_db, get_connection

from backend.migrate_requirement_reviews import migrate as migrate_requirement_reviews
from backend.migrate_test_case_reviews import migrate as migrate_test_case_reviews
from backend.migrate_test_case_review_history import migrate as migrate_test_case_review_history
from backend.migrate_test_case_traceability import migrate as migrate_test_case_traceability
from backend.migrate_execution_steps import migrate as migrate_execution_steps
from backend.migrate_project_authorization import migrate as migrate_project_authorization
from backend.migrate_javascript_scripts import migrate as migrate_javascript_scripts
from backend.migrate_javascript_execution_metadata import migrate as migrate_javascript_execution_metadata
from backend.migrate_user_authentication import migrate as migrate_user_authentication
from backend.migrate_login_rate_limits import migrate as migrate_login_rate_limits
from backend.migrate_login_rate_limit_reservations import (
    migrate as migrate_login_rate_limit_reservations,
)

from backend.migrate_test_case_scenario_identity import migrate as migrate_test_case_scenario_identity

MIGRATIONS = [
    ("001", "Requirement reviews", migrate_requirement_reviews),
    ("002", "Test case reviews", migrate_test_case_reviews),
    ("003", "Test case review history", migrate_test_case_review_history),
    ("004", "Test case traceability", migrate_test_case_traceability),
    ("005", "Execution steps", migrate_execution_steps),
    ("006", "Project authorization", migrate_project_authorization),
    ("007", "JavaScript scripts", migrate_javascript_scripts),
    ("008", "JavaScript execution metadata", migrate_javascript_execution_metadata),
    ("009", "User authentication and authorization", migrate_user_authentication),
    ("010", "Login rate limiting", migrate_login_rate_limits),
    (
    "011",
    "Login rate-limit reservation recovery",
    migrate_login_rate_limit_reservations,
    ),
    
    ("012", "Test case scenario identity", migrate_test_case_scenario_identity),
    ]


def initialize_migration_tracking():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                migration_name TEXT NOT NULL,
                applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)


def is_migration_applied(version):
    with get_connection() as conn:
        result = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version = ?",
            (version,)
        ).fetchone()

    return result is not None


def record_migration(version, migration_name):
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO schema_migrations (version, migration_name)
            VALUES (?, ?)
        """, (version, migration_name))


def initialize_application_database():
    print("Initializing application database...")

    init_db()
    print("Base database initialized.")

    initialize_migration_tracking()

    for version, migration_name, migration_function in MIGRATIONS:
        if is_migration_applied(version):
            print(
                f"Skipping migration {version}: "
                f"{migration_name} (already applied)"
            )
            continue

        print(f"Running migration {version}: {migration_name}")

        migration_function()
        record_migration(version, migration_name)

        print(f"Completed migration {version}: {migration_name}")

    print("Application database initialization completed.")
