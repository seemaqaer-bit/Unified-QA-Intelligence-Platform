import sqlite3
from contextlib import closing

import pytest

import backend.database as database
import backend.migrate_requirement_reviews as requirement_reviews
import backend.migrate_test_case_reviews as test_case_reviews
import backend.migrate_test_case_review_history as review_history
import backend.migrate_test_case_traceability as traceability
import backend.migrate_javascript_scripts as javascript_scripts
import backend.migrate_javascript_execution_metadata as javascript_metadata

from backend.startup import initialize_application_database
from backend.auth.password import hash_password, verify_password
from backend.bootstrap_admin import create_initial_admin, main


@pytest.fixture
def bootstrap_db(monkeypatch, tmp_path):
    test_db_path = tmp_path / "bootstrap_test.db"

    monkeypatch.setattr(database, "DB_PATH", test_db_path)

    migration_modules = (
        requirement_reviews,
        test_case_reviews,
        review_history,
        traceability,
        javascript_scripts,
        javascript_metadata,
    )

    for module in migration_modules:
        monkeypatch.setattr(module, "DB_PATH", test_db_path)

    monkeypatch.setattr(
        javascript_metadata,
        "BACKUP_PATH",
        tmp_path / "bootstrap_backup.db",
    )

    initialize_application_database()

    return test_db_path


def insert_existing_admin(db_path, is_active=1):
    password_hash = hash_password("ExistingAdminPassword123!")

    with closing(sqlite3.connect(db_path)) as conn:
        cursor = conn.execute(
            """
            INSERT INTO users (
                email,
                password_hash,
                display_name,
                is_active,
                is_platform_admin
            )
            VALUES (?, ?, ?, ?, 1)
            """,
            (
                "existing-admin@example.com",
                password_hash,
                "Existing Admin",
                is_active,
            ),
        )
        conn.commit()
        return cursor.lastrowid


def test_bootstrap_creates_initial_admin_and_audit_event(bootstrap_db):
    password = "InitialAdminPassword123!"

    user_id = create_initial_admin(
        email="admin@example.com",
        display_name="Initial Admin",
        password=password,
    )

    with closing(sqlite3.connect(bootstrap_db)) as conn:
        conn.row_factory = sqlite3.Row

        user = conn.execute(
            "SELECT * FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()

        audit = conn.execute(
            """
            SELECT *
            FROM security_audit_events
            WHERE event_type = 'platform_admin_bootstrapped'
            """
        ).fetchone()

    assert user is not None
    assert user["is_active"] == 1
    assert user["is_platform_admin"] == 1
    assert user["email"] == "admin@example.com"
    assert user["display_name"] == "Initial Admin"
    assert user["password_hash"] != password
    assert verify_password(user["password_hash"], password)

    assert audit is not None
    assert audit["actor_user_id"] == user_id
    assert audit["target_type"] == "user"
    assert audit["target_id"] == str(user_id)


def test_bootstrap_rejects_existing_active_admin(bootstrap_db):
    insert_existing_admin(bootstrap_db, is_active=1)

    with pytest.raises(
        RuntimeError,
        match="administrator already exists",
    ):
        create_initial_admin(
            email="another-admin@example.com",
            display_name="Another Admin",
            password="AnotherAdminPassword123!",
        )


def test_bootstrap_rejects_existing_inactive_admin(bootstrap_db):
    insert_existing_admin(bootstrap_db, is_active=0)

    with pytest.raises(
        RuntimeError,
        match="administrator already exists",
    ):
        create_initial_admin(
            email="another-admin@example.com",
            display_name="Another Admin",
            password="AnotherAdminPassword123!",
        )


def test_bootstrap_rolls_back_user_if_audit_event_fails(bootstrap_db):
    with closing(sqlite3.connect(bootstrap_db)) as conn:
        conn.execute(
            """
            CREATE TRIGGER reject_bootstrap_audit
            BEFORE INSERT ON security_audit_events
            BEGIN
                SELECT RAISE(ABORT, 'audit insert rejected');
            END;
            """
        )
        conn.commit()

    with pytest.raises(sqlite3.IntegrityError):
        create_initial_admin(
            email="rollback-admin@example.com",
            display_name="Rollback Admin",
            password="RollbackAdminPassword123!",
        )

    with closing(sqlite3.connect(bootstrap_db)) as conn:
        admin_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM users
            WHERE is_platform_admin = 1
            """
        ).fetchone()[0]

        audit_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM security_audit_events
            WHERE event_type = 'platform_admin_bootstrapped'
            """
        ).fetchone()[0]

    assert admin_count == 0
    assert audit_count == 0

from concurrent.futures import ThreadPoolExecutor


def test_concurrent_bootstrap_creates_only_one_admin(bootstrap_db):
    def attempt_bootstrap(email):
        try:
            return create_initial_admin(
                email=email,
                display_name="Concurrent Admin",
                password="ConcurrentAdminPassword123!",
            )
        except RuntimeError:
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                attempt_bootstrap,
                [
                    "admin-one@example.com",
                    "admin-two@example.com",
                ],
            )
        )

    successful_results = [
        result for result in results if result is not None
    ]

    assert len(successful_results) == 1

    with sqlite3.connect(bootstrap_db) as conn:
        admin_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM users
            WHERE is_platform_admin = 1
            """
        ).fetchone()[0]

        audit_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM security_audit_events
            WHERE event_type = 'platform_admin_bootstrapped'
            """
        ).fetchone()[0]

    assert admin_count == 1
    assert audit_count == 1   
def test_main_rejects_password_mismatch(monkeypatch, capsys):
    import backend.bootstrap_admin as bootstrap

    monkeypatch.setattr(
        bootstrap,
        "initialize_application_database",
        lambda: None,
    )

    inputs = iter([
        "admin@example.com",
        "Initial Admin",
    ])

    passwords = iter([
        "InitialAdminPassword123!",
        "DifferentPassword123!",
    ])

    monkeypatch.setattr("builtins.input", lambda prompt: next(inputs))
    monkeypatch.setattr(
        bootstrap.getpass,
        "getpass",
        lambda prompt: next(passwords),
    )

    monkeypatch.setattr(
        bootstrap,
        "create_initial_admin",
        lambda **kwargs: pytest.fail("Admin creation must not run"),
    )

    with pytest.raises(SystemExit) as exc:
        main()

    assert exc.value.code == 1
    assert "Admin bootstrap rejected" in capsys.readouterr().out


def test_main_handles_unexpected_database_error(monkeypatch, capsys):
    import backend.bootstrap_admin as bootstrap

    def fail_initialization():
        raise sqlite3.OperationalError("internal database details")

    monkeypatch.setattr(
        bootstrap,
        "initialize_application_database",
        fail_initialization,
    )

    with pytest.raises(SystemExit) as exc:
        main()

    output = capsys.readouterr().out

    assert exc.value.code == 1
    assert "Admin bootstrap could not be completed" in output
    assert "internal database details" not in output


def test_main_handles_keyboard_interrupt(monkeypatch, capsys):
    import backend.bootstrap_admin as bootstrap

    monkeypatch.setattr(
        bootstrap,
        "initialize_application_database",
        lambda: (_ for _ in ()).throw(KeyboardInterrupt()),
    )

    with pytest.raises(SystemExit) as exc:
        main()

    assert exc.value.code == 1
    assert "Bootstrap cancelled" in capsys.readouterr().out