
import sqlite3
import json
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from backend.main import app
import backend.main as main
import backend.routers.requirements as requirements_router
import backend.routers.requirement_reviews as requirement_reviews_router
import backend.routers.test_cases as test_cases_router



@pytest.fixture(autouse=True)
def legacy_authorization_overrides():
    """Bypass authentication for requirement business-logic tests."""
    from backend.auth import dependencies as auth_dependencies

    original_overrides = app.dependency_overrides.copy()

    test_user = {
        "user_id": 1,
        "id": 1,
        "email": "legacy-test-admin@example.com",
        "display_name": "QA Reviewer",
        "is_active": True,
        "is_platform_admin": True,
    }

    modules = (
        requirements_router,
        requirement_reviews_router,
        test_cases_router,
    )

    def collect_dependencies(dependencies):
        for dep in dependencies:
            yield dep
            yield from collect_dependencies(dep.dependencies)

    for module in modules:
        for route in module.router.routes:
            dependant = getattr(route, "dependant", None)
            if dependant is None:
                continue

            for dep in collect_dependencies(dependant.dependencies):
                call = dep.call
                if call is None:
                    continue

                if call is auth_dependencies.get_current_user:
                    app.dependency_overrides[call] = lambda: test_user

                elif call is auth_dependencies.require_csrf:
                    app.dependency_overrides[call] = lambda: None

                elif (
                    getattr(call, "__module__", "")
                    == "backend.auth.dependencies"
                    and getattr(call, "__qualname__", "").startswith(
                        "require_project_permission.<locals>.dependency"
                    )
                ):
                    app.dependency_overrides[call] = lambda: test_user

    yield

    app.dependency_overrides.clear()
    app.dependency_overrides.update(original_overrides)




@pytest.fixture(autouse=True)
def disable_application_startup_migrations(monkeypatch):
    """
    API tests use isolated databases and router-level DB connections.
    Startup migrations are tested separately.
    """
    monkeypatch.setattr(
        main,
        "initialize_application_database",
        lambda: None,
    )
@pytest.fixture
def isolated_db(tmp_path):
    db_path = tmp_path / "requirements_test.db"

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")

    conn.executescript("""
        CREATE TABLE projects (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL
        );

        CREATE TABLE requirement_documents (
            id INTEGER PRIMARY KEY,
            project_id INTEGER NOT NULL,
            file_name TEXT NOT NULL,
            extracted_text TEXT,
            FOREIGN KEY(project_id) REFERENCES projects(id)
        );

        CREATE TABLE extracted_requirements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            document_id INTEGER,
            requirement_key TEXT,
            title TEXT NOT NULL,
            description TEXT,
            priority TEXT DEFAULT 'medium',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            review_status TEXT NOT NULL DEFAULT 'pending'
                CHECK(review_status IN ('pending', 'approved', 'rejected')),
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(document_id) REFERENCES requirement_documents(id)
        );

        CREATE TABLE acceptance_criteria (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            requirement_id INTEGER NOT NULL,
            criterion_key TEXT,
            description TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(requirement_id)
                REFERENCES extracted_requirements(id)
                ON DELETE CASCADE
        );

        
        CREATE TABLE test_cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            requirement_id INTEGER,
            title TEXT NOT NULL,
            preconditions TEXT,
            test_steps TEXT,
            test_data TEXT,
            expected_result TEXT,
            status TEXT DEFAULT 'draft',
            test_type TEXT,
            priority TEXT DEFAULT 'medium',
            review_status TEXT DEFAULT 'pending',
            reviewer TEXT,
            review_comment TEXT,
            reviewed_at TEXT,
            acceptance_criterion_id INTEGER,
            execution_steps TEXT,
            scenario_key TEXT,
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(requirement_id) REFERENCES extracted_requirements(id),
            FOREIGN KEY(acceptance_criterion_id)
                REFERENCES acceptance_criteria(id)
        );

        CREATE TABLE test_case_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            test_case_id INTEGER NOT NULL,
            decision TEXT NOT NULL
                CHECK (decision IN ('approved', 'rejected')),
            reviewer TEXT NOT NULL,
            comment TEXT,
            reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (test_case_id)
                REFERENCES test_cases(id)
                ON DELETE CASCADE
        );

        CREATE INDEX idx_test_case_reviews_test_case_id
        ON test_case_reviews(test_case_id);

        CREATE TABLE requirement_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            requirement_id INTEGER NOT NULL,
            decision TEXT NOT NULL,
            reviewer TEXT NOT NULL,
            comment TEXT,
            reviewed_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(requirement_id)
                REFERENCES extracted_requirements(id)
                ON DELETE CASCADE
        );

        INSERT INTO projects (id, name)
        VALUES (1, 'Isolated Requirement API Test');

        INSERT INTO requirement_documents (
            id, project_id, file_name, extracted_text
        )
        VALUES (
            1, 1, 'requirements.txt', 'Sample requirement document'
        );
    """)

    conn.commit()
    conn.close()

    return db_path


def test_extract_and_save_new_requirement(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirements_router,
        "get_connection",
        test_connection
    )

    monkeypatch.setattr(
        requirements_router,
        "normalize_requirements",
        lambda text: {
            "requirements": [
                {
                    "requirement_key": "REQ-001",
                    "title": "User Login",
                    "description": "Users can log in securely.",
                    "priority": "high",
                    "acceptance_criteria": [
                        "Valid credentials allow login.",
                        "Invalid credentials show an error."
                    ]
                }
            ],
            "extraction_method": "ollama",
            "warnings": []
        }
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/projects/1/requirements/extract/1"
        )

    assert response.status_code == 200

    data = response.json()

    assert data["requirements_saved"] == 1
    assert data["extraction_method"] == "ollama"
    assert data["warnings"] == []

    conn = sqlite3.connect(isolated_db)
    conn.row_factory = sqlite3.Row

    requirement = conn.execute(
        "SELECT * FROM extracted_requirements"
    ).fetchone()

    criteria = conn.execute(
        """
        SELECT criterion_key, description
        FROM acceptance_criteria
        WHERE requirement_id = ?
        ORDER BY id
        """,
        (requirement["id"],)
    ).fetchall()

    conn.close()

    assert requirement["requirement_key"] == "REQ-001"
    assert requirement["priority"] == "high"
    assert requirement["review_status"] == "pending"

    assert len(criteria) == 2
    assert criteria[0]["criterion_key"] == "REQ-001-AC-001"
    assert criteria[1]["criterion_key"] == "REQ-001-AC-002"

def test_repeated_extraction_does_not_create_duplicates(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirements_router,
        "get_connection",
        test_connection
    )

    monkeypatch.setattr(
        requirements_router,
        "normalize_requirements",
        lambda text: {
            "requirements": [
                {
                    "requirement_key": "REQ-001",
                    "title": "User Login",
                    "description": "Users can log in securely.",
                    "priority": "high",
                    "acceptance_criteria": [
                        "Valid credentials allow login.",
                        "Invalid credentials show an error."
                    ]
                }
            ],
            "extraction_method": "ollama",
            "warnings": []
        }
    )

    with TestClient(app) as client:
        first = client.post(
            "/api/projects/1/requirements/extract/1"
        )

        second = client.post(
            "/api/projects/1/requirements/extract/1"
        )

    assert first.status_code == 200
    assert second.status_code == 200

    conn = sqlite3.connect(isolated_db)

    requirement_count = conn.execute(
        "SELECT COUNT(*) FROM extracted_requirements"
    ).fetchone()[0]

    criteria_count = conn.execute(
        "SELECT COUNT(*) FROM acceptance_criteria"
    ).fetchone()[0]

    conn.close()

    assert requirement_count == 1
    assert criteria_count == 2

def test_idless_requirement_preserves_criterion_keys(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirements_router,
        "get_connection",
        test_connection
    )

    monkeypatch.setattr(
        requirements_router,
        "normalize_requirements",
        lambda text: {
            "requirements": [
                {
                    "requirement_key": None,
                    "title": "Password Reset",
                    "description": "Users can reset their password.",
                    "priority": "medium",
                    "acceptance_criteria": [
                        "Reset link is sent to registered email.",
                        "Expired reset links are rejected."
                    ]
                }
            ],
            "extraction_method": "ollama",
            "warnings": ["Requirement ID missing."]
        }
    )

    with TestClient(app) as client:
        first = client.post(
            "/api/projects/1/requirements/extract/1"
        )

        second = client.post(
            "/api/projects/1/requirements/extract/1"
        )

    assert first.status_code == 200
    assert second.status_code == 200

    conn = sqlite3.connect(isolated_db)
    conn.row_factory = sqlite3.Row

    requirements = conn.execute(
        "SELECT id, requirement_key FROM extracted_requirements"
    ).fetchall()

    criteria = conn.execute(
        """
        SELECT criterion_key, description
        FROM acceptance_criteria
        WHERE requirement_id = ?
        ORDER BY id
        """,
        (requirements[0]["id"],)
    ).fetchall()

    conn.close()

    assert len(requirements) == 1
    assert requirements[0]["requirement_key"] is None

    assert len(criteria) == 2
    assert criteria[0]["criterion_key"] == (
        f"REQ-{requirements[0]['id']}-AC-001"
    )
    assert criteria[1]["criterion_key"] == (
        f"REQ-{requirements[0]['id']}-AC-002"
    )

def test_linked_criterion_preserves_existing_test_case_link_on_reextraction(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirements_router,
        "get_connection",
        test_connection
    )

    extraction = {
        "requirements": [
            {
                "requirement_key": "REQ-001",
                "title": "User Login",
                "description": "Users can log in securely.",
                "priority": "high",
                "acceptance_criteria": [
                    "Valid credentials allow login.",
                    "Invalid credentials show an error."
                ]
            }
        ],
        "extraction_method": "ollama",
        "warnings": []
    }

    monkeypatch.setattr(
        requirements_router,
        "normalize_requirements",
        lambda text: extraction
    )

    with TestClient(app) as client:
        first = client.post(
            "/api/projects/1/requirements/extract/1"
        )

        assert first.status_code == 200

        conn = sqlite3.connect(isolated_db)
        conn.row_factory = sqlite3.Row

        requirement = conn.execute(
            "SELECT id FROM extracted_requirements"
        ).fetchone()

        criterion = conn.execute(
            """
            SELECT id, description
            FROM acceptance_criteria
            WHERE requirement_id = ?
            ORDER BY id
            LIMIT 1
            """,
            (requirement["id"],)
        ).fetchone()

        conn.execute(
            """
            INSERT INTO test_cases (
                project_id,
                requirement_id,
                title,
                acceptance_criterion_id
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                1,
                requirement["id"],
                "Verify valid login",
                criterion["id"]
            )
        )

        conn.commit()
        conn.close()

        # Attempt to modify the linked criterion.
        extraction["requirements"][0]["acceptance_criteria"][0] = (
            "Valid credentials must be rejected."
        )

        second = client.post(
            "/api/projects/1/requirements/extract/1"
        )

    assert second.status_code == 409

    conn = sqlite3.connect(isolated_db)
    conn.row_factory = sqlite3.Row

    unchanged = conn.execute(
        """
        SELECT description
        FROM acceptance_criteria
        WHERE id = ?
        """,
        (criterion["id"],)
    ).fetchone()

    linked_test = conn.execute(
        """
        SELECT COUNT(*)
        FROM test_cases
        WHERE acceptance_criterion_id = ?
        """,
        (criterion["id"],)
    ).fetchone()[0]

    conn.close()

    assert unchanged["description"] == "Valid credentials allow login."
    assert linked_test == 1


def test_linked_criterion_cannot_be_changed_by_reextraction(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirements_router,
        "get_connection",
        test_connection
    )

    extraction = {
        "requirements": [
            {
                "requirement_key": "REQ-001",
                "title": "User Login",
                "description": "Users can log in securely.",
                "priority": "high",
                "acceptance_criteria": [
                    "Valid credentials allow login.",
                    "Invalid credentials show an error."
                ]
            }
        ],
        "extraction_method": "ollama",
        "warnings": []
    }

    monkeypatch.setattr(
        requirements_router,
        "normalize_requirements",
        lambda text: extraction
    )

    with TestClient(app) as client:
        # First extraction creates the requirement and criteria.
        first = client.post(
            "/api/projects/1/requirements/extract/1"
        )

        assert first.status_code == 200

        conn = sqlite3.connect(isolated_db)
        conn.row_factory = sqlite3.Row

        requirement = conn.execute(
            "SELECT id FROM extracted_requirements"
        ).fetchone()

        criterion = conn.execute(
            """
            SELECT id, description
            FROM acceptance_criteria
            WHERE requirement_id = ?
            ORDER BY id
            LIMIT 1
            """,
            (requirement["id"],)
        ).fetchone()

        # Link a test case to the first acceptance criterion.
        conn.execute(
            """
            INSERT INTO test_cases (
                project_id,
                requirement_id,
                title,
                acceptance_criterion_id
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                1,
                requirement["id"],
                "Verify valid login",
                criterion["id"]
            )
        )

        conn.commit()
        conn.close()

        # Try to change the linked acceptance criterion.
        extraction["requirements"][0]["acceptance_criteria"][0] = (
            "Valid credentials must be rejected."
        )

        second = client.post(
            "/api/projects/1/requirements/extract/1"
        )

    # The API must reject the change.
    assert second.status_code == 409

    conn = sqlite3.connect(isolated_db)
    conn.row_factory = sqlite3.Row

    unchanged = conn.execute(
        """
        SELECT description
        FROM acceptance_criteria
        WHERE id = ?
        """,
        (criterion["id"],)
    ).fetchone()

    linked_test_count = conn.execute(
        """
        SELECT COUNT(*)
        FROM test_cases
        WHERE acceptance_criterion_id = ?
        """,
        (criterion["id"],)
    ).fetchone()[0]

    conn.close()

    # Verify the original criterion and test-case link remain intact.
    assert unchanged["description"] == "Valid credentials allow login."
    assert linked_test_count == 1

def test_requirement_approval_updates_status_and_saves_history(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirement_reviews_router,
        "get_connection",
        test_connection
    )

    # Seed one pending requirement.
    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id,
            document_id,
            requirement_key,
            title,
            description,
            priority
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            1,
            1,
            "REQ-APP-001",
            "User Login",
            "Users can log in securely.",
            "high"
        )
    )

    requirement_id = cursor.lastrowid
    conn.commit()
    conn.close()

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/1/requirements/{requirement_id}/review",
            json={
                "decision": "approved",
                "reviewer": "QA Reviewer",
                "comment": "Requirement reviewed and verified."
            }
        )

        assert response.status_code == 200

        history_response = client.get(
            f"/api/projects/1/requirements/{requirement_id}/review-history"
        )

    assert history_response.status_code == 200

    history_data = history_response.json()

    assert history_data["history_count"] == 1
    assert history_data["history"][0]["decision"] == "approved"
    assert history_data["history"][0]["reviewer"] == "QA Reviewer"
    assert history_data["history"][0]["comment"] == (
        "Requirement reviewed and verified."
    )

    conn = sqlite3.connect(isolated_db)

    status = conn.execute(
        """
        SELECT review_status
        FROM extracted_requirements
        WHERE id = ?
        """,
        (requirement_id,)
    ).fetchone()[0]

    conn.close()

    assert status == "approved"

def test_requirement_rejection_requires_comment(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirement_reviews_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-REJ-001",
            "Payment Validation",
            "Validate payment details.",
            "high"
        )
    )

    requirement_id = cursor.lastrowid
    conn.commit()
    conn.close()

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/1/requirements/{requirement_id}/review",
            json={
                "decision": "rejected",
                "reviewer": "QA Reviewer",
                "comment": ""
            }
        )

    assert response.status_code == 422

    conn = sqlite3.connect(isolated_db)

    status = conn.execute(
        "SELECT review_status FROM extracted_requirements WHERE id = ?",
        (requirement_id,)
    ).fetchone()[0]

    history_count = conn.execute(
        "SELECT COUNT(*) FROM requirement_reviews WHERE requirement_id = ?",
        (requirement_id,)
    ).fetchone()[0]

    conn.close()

    assert status == "pending"
    assert history_count == 0

def test_requirement_cannot_be_reviewed_twice(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirement_reviews_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-DUP-001",
            "User Registration",
            "Users can register.",
            "medium"
        )
    )

    requirement_id = cursor.lastrowid
    conn.commit()
    conn.close()

    review_url = (
        f"/api/projects/1/requirements/{requirement_id}/review"
    )

    with TestClient(app) as client:
        first_response = client.post(
            review_url,
            json={
                "decision": "approved",
                "reviewer": "QA Reviewer",
                "comment": "Verified."
            }
        )

        second_response = client.post(
            review_url,
            json={
                "decision": "rejected",
                "reviewer": "QA Reviewer",
                "comment": "Trying a second review."
            }
        )

    assert first_response.status_code == 200
    assert second_response.status_code == 409

    conn = sqlite3.connect(isolated_db)

    history_count = conn.execute(
        "SELECT COUNT(*) FROM requirement_reviews WHERE requirement_id = ?",
        (requirement_id,)
    ).fetchone()[0]

    status = conn.execute(
        "SELECT review_status FROM extracted_requirements WHERE id = ?",
        (requirement_id,)
    ).fetchone()[0]

    conn.close()

    assert history_count == 1
    assert status == "approved"

def test_requirement_review_rejects_wrong_project(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirement_reviews_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-OWNER-001",
            "Account Security",
            "Protect user accounts.",
            "high"
        )
    )

    requirement_id = cursor.lastrowid
    conn.commit()
    conn.close()

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/999/requirements/{requirement_id}/review",
            json={
                "decision": "approved",
                "reviewer": "QA Reviewer",
                "comment": "Verified."
            }
        )

    assert response.status_code == 404

    conn = sqlite3.connect(isolated_db)

    status = conn.execute(
        "SELECT review_status FROM extracted_requirements WHERE id = ?",
        (requirement_id,)
    ).fetchone()[0]

    history_count = conn.execute(
        "SELECT COUNT(*) FROM requirement_reviews WHERE requirement_id = ?",
        (requirement_id,)
    ).fetchone()[0]

    conn.close()

    assert status == "pending"
    assert history_count == 0

def test_pending_requirements_returns_only_pending_with_criteria_count(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirement_reviews_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    pending_cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-PENDING-001",
            "Login Validation",
            "Validate user login.",
            "high"
        )
    )

    pending_id = pending_cursor.lastrowid

    approved_cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-APPROVED-001",
            "Profile Validation",
            "Validate user profile.",
            "medium",
            "approved"
        )
    )

    approved_id = approved_cursor.lastrowid

    conn.execute(
        """
        INSERT INTO acceptance_criteria (requirement_id, criterion_key, description)
        VALUES (?, ?, ?)
        """,
        (pending_id, "AC-001", "Valid credentials should allow login.")
    )

    conn.execute(
        """
        INSERT INTO acceptance_criteria (requirement_id, criterion_key, description)
        VALUES (?, ?, ?)
        """,
        (pending_id, "AC-002", "Invalid credentials should show an error.")
    )

    conn.execute(
        """
        INSERT INTO acceptance_criteria (requirement_id, criterion_key, description)
        VALUES (?, ?, ?)
        """,
        (approved_id, "AC-003", "Profile details should be displayed.")
    )

    conn.commit()
    conn.close()

    with TestClient(app) as client:
        response = client.get("/api/projects/1/requirements/pending")

    assert response.status_code == 200

    data = response.json()

    assert data["project_id"] == 1
    assert data["pending_count"] == 1
    assert len(data["requirements"]) == 1

    requirement = data["requirements"][0]

    assert requirement["id"] == pending_id
    assert requirement["review_status"] == "pending"
    assert requirement["acceptance_criteria_count"] == 2

    assert all(
        item["id"] != approved_id
        for item in data["requirements"]
    )

def test_pending_requirement_cannot_generate_test_cases(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    generator_calls = []

    def fake_generator(requirement, criteria):
        generator_calls.append((requirement, criteria))
        return []

    monkeypatch.setattr(
        test_cases_router,
        "generate_test_cases",
        fake_generator
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-GEN-001",
            "User Login",
            "Users can log in.",
            "high"
        )
    )

    requirement_id = cursor.lastrowid

    conn.execute(
        """
        INSERT INTO acceptance_criteria (
            requirement_id, criterion_key, description
        )
        VALUES (?, ?, ?)
        """,
        (
            requirement_id,
            "REQ-GEN-001-AC-001",
            "Valid credentials allow login."
        )
    )

    conn.commit()
    conn.close()

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/1/test-cases/generate/{requirement_id}"
        )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Only approved requirements can generate test cases."
    )

    assert generator_calls == []

def test_approved_requirement_generates_linked_pending_test_case(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    def fake_generator(requirement, criteria):
        assert requirement["review_status"] == "approved"
        assert len(criteria) == 1

        return [{
            "requirement_key": "REQ-GEN-002",
            "criterion_key": "REQ-GEN-002-AC-001",
            "criterion_id": criteria[0]["id"],
            "scenario_code": "login.valid_credentials",
            "title": "Verify successful user login",
            "test_type": "positive",
            "priority": "high",
            "preconditions": "User account exists.",
            "test_steps": [
                "Open login page.",
                "Enter valid credentials.",
                "Click Login."
            ],
            "test_data": "Valid test account",
            "expected_result": "User should log in successfully."
        }]

    monkeypatch.setattr(
        test_cases_router,
        "generate_test_cases",
        fake_generator
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-GEN-002",
            "User Login",
            "Users can log in securely.",
            "high",
            "approved"
        )
    )

    requirement_id = cursor.lastrowid

    criterion_cursor = conn.execute(
        """
        INSERT INTO acceptance_criteria (
            requirement_id, criterion_key, description
        )
        VALUES (?, ?, ?)
        """,
        (
            requirement_id,
            "REQ-GEN-002-AC-001",
            "Valid credentials allow login."
        )
    )

    criterion_id = criterion_cursor.lastrowid

    conn.commit()
    conn.close()

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/1/test-cases/generate/{requirement_id}"
        )

    assert response.status_code == 200

    data = response.json()

    assert data["generated_count"] == 1
    assert data["inserted_count"] == 1
    assert data["updated_count"] == 0
    assert data["skipped_count"] == 0

    conn = sqlite3.connect(isolated_db)
    conn.row_factory = sqlite3.Row

    test_case = conn.execute(
        "SELECT * FROM test_cases WHERE requirement_id = ?",
        (requirement_id,)
    ).fetchone()

    conn.close()

    assert test_case is not None
    assert test_case["acceptance_criterion_id"] == criterion_id
    assert test_case["review_status"] == "pending"
    assert test_case["status"] == "draft"
    assert test_case["test_type"] == "positive"

    assert json.loads(test_case["test_steps"]) == [
        "Open login page.",
        "Enter valid credentials.",
        "Click Login."
    ]

def test_regeneration_updates_pending_test_case_without_duplicate(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    generation_count = {"value": 0}

    def fake_generator(requirement, criteria):
        generation_count["value"] += 1

        title = (
            "Verify successful user login"
            if generation_count["value"] == 1
            else "Verify updated login scenario"
        )

        return [{
            "requirement_key": "REQ-REGEN-001",
            "criterion_key": "REQ-REGEN-001-AC-001",
            "criterion_id": criteria[0]["id"],
            "scenario_code": "login.valid_credentials",
            "title": title,
            "test_type": "positive",
            "priority": "high",
            "preconditions": "User account exists.",
            "test_steps": ["Open login page.", "Click Login."],
            "test_data": "Valid test account",
            "expected_result": "User should log in successfully."
        }]

    monkeypatch.setattr(
        test_cases_router,
        "generate_test_cases",
        fake_generator
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-REGEN-001",
            "User Login",
            "Users can log in.",
            "high",
            "approved"
        )
    )

    requirement_id = cursor.lastrowid

    conn.execute(
        """
        INSERT INTO acceptance_criteria (
            requirement_id, criterion_key, description
        )
        VALUES (?, ?, ?)
        """,
        (
            requirement_id,
            "REQ-REGEN-001-AC-001",
            "Valid credentials allow login."
        )
    )

    conn.commit()
    conn.close()

    with TestClient(app) as client:
        first_response = client.post(
            f"/api/projects/1/test-cases/generate/{requirement_id}"
        )

        second_response = client.post(
            f"/api/projects/1/test-cases/generate/{requirement_id}"
        )

    assert first_response.status_code == 200
    assert first_response.json()["inserted_count"] == 1

    assert second_response.status_code == 200

    second_data = second_response.json()
    assert second_data["generated_count"] == 1
    assert second_data["inserted_count"] == 0
    assert second_data["updated_count"] == 1
    assert second_data["skipped_count"] == 0

    conn = sqlite3.connect(isolated_db)
    conn.row_factory = sqlite3.Row

    rows = conn.execute(
        """
        SELECT *
        FROM test_cases
        WHERE requirement_id = ?
        """,
        (requirement_id,)
    ).fetchall()

    conn.close()

    assert len(rows) == 1
    assert rows[0]["title"] == "Verify updated login scenario"
    assert rows[0]["review_status"] == "pending"

def test_regeneration_preserves_approved_test_case(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    def fake_generator(requirement, criteria):
        return [{
            "requirement_key": "REQ-PROTECT-001",
            "criterion_key": "REQ-PROTECT-001-AC-001",
            "criterion_id": criteria[0]["id"],
            "scenario_code": "login.valid_credentials",
            "title": "New generated login title",
            "test_type": "positive",
            "priority": "high",
            "preconditions": "New precondition",
            "test_steps": ["New step"],
            "test_data": "New data",
            "expected_result": "New expected result"
        }]

    monkeypatch.setattr(
        test_cases_router,
        "generate_test_cases",
        fake_generator
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-PROTECT-001",
            "User Login",
            "Users can log in.",
            "high",
            "approved"
        )
    )
    requirement_id = cursor.lastrowid

    cursor = conn.execute(
        """
        INSERT INTO acceptance_criteria (
            requirement_id, criterion_key, description
        )
        VALUES (?, ?, ?)
        """,
        (
            requirement_id,
            "REQ-PROTECT-001-AC-001",
            "Valid credentials allow login."
        )
    )
    criterion_id = cursor.lastrowid

    conn.execute(
        """
        INSERT INTO test_cases (
            project_id, requirement_id, title,
            preconditions, test_steps, test_data,
            expected_result, status, test_type,
            priority, review_status, acceptance_criterion_id,
            scenario_key
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, requirement_id,
            "Previously approved login test",
            "Original precondition",
            '["Original step"]',
            "Original data",
            "Original expected result",
            "approved",
            "positive",
            "medium",
            "approved",
            criterion_id,
            "v1:login.valid_credentials"
        )
    )

    conn.commit()
    conn.close()

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/1/test-cases/generate/{requirement_id}"
        )

    assert response.status_code == 200

    data = response.json()
    assert data["generated_count"] == 1
    assert data["inserted_count"] == 0
    assert data["updated_count"] == 0
    assert data["skipped_count"] == 1

    conn = sqlite3.connect(isolated_db)
    conn.row_factory = sqlite3.Row

    rows = conn.execute(
        """
        SELECT *
        FROM test_cases
        WHERE requirement_id = ?
        """,
        (requirement_id,)
    ).fetchall()

    conn.close()

    assert len(rows) == 1
    assert rows[0]["title"] == "Previously approved login test"
    assert rows[0]["preconditions"] == "Original precondition"
    assert rows[0]["review_status"] == "approved"
    assert rows[0]["status"] == "approved"


def test_generation_skips_unmatched_acceptance_criterion(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    def fake_generator(requirement, criteria):
        return [{
            "requirement_key": "REQ-MAP-001",
            "criterion_key": "UNKNOWN-AC-999",
            "criterion_id": -1,
            "scenario_code": "login.unmatched_criterion",
            "title": "Test with unmatched criterion",
            "test_type": "positive",
            "priority": "medium",
            "preconditions": "User exists",
            "test_steps": ["Open application"],
            "test_data": "Valid user",
            "expected_result": "Application opens"
        }]

    monkeypatch.setattr(
        test_cases_router,
        "generate_test_cases",
        fake_generator
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-MAP-001",
            "Application Login",
            "User can access the application.",
            "medium",
            "approved"
        )
    )
    requirement_id = cursor.lastrowid

    conn.execute(
        """
        INSERT INTO acceptance_criteria (
            requirement_id, criterion_key, description
        )
        VALUES (?, ?, ?)
        """,
        (
            requirement_id,
            "REQ-MAP-001-AC-001",
            "Valid user can access the application."
        )
    )

    conn.commit()
    conn.close()

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/1/test-cases/generate/{requirement_id}"
        )

    assert response.status_code == 200

    data = response.json()
    assert data["generated_count"] == 1
    assert data["inserted_count"] == 0
    assert data["updated_count"] == 0
    assert data["skipped_count"] == 1

    conn = sqlite3.connect(isolated_db)

    count = conn.execute(
        """
        SELECT COUNT(*)
        FROM test_cases
        WHERE requirement_id = ?
        """,
        (requirement_id,)
    ).fetchone()[0]

    conn.close()

    assert count == 0

def test_test_case_listing_filters_and_serializes_steps(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-LIST-001",
            "Login requirement",
            "Users can log in.",
            "high",
            "approved"
        )
    )
    requirement_id = cursor.lastrowid

    cursor = conn.execute(
        """
        INSERT INTO acceptance_criteria (
            requirement_id, criterion_key, description
        )
        VALUES (?, ?, ?)
        """,
        (
            requirement_id,
            "REQ-LIST-001-AC-001",
            "Valid credentials allow login."
        )
    )
    criterion_id = cursor.lastrowid

    conn.execute(
        """
        INSERT INTO test_cases (
            project_id, requirement_id, title,
            preconditions, test_steps, test_data,
            expected_result, status, test_type,
            priority, review_status, acceptance_criterion_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, requirement_id,
            "Verify valid login",
            "User account exists",
            '["Open login page", "Enter valid credentials"]',
            "Valid user",
            "Login succeeds",
            "draft",
            "positive",
            "high",
            "pending",
            criterion_id
        )
    )

    conn.execute(
        """
        INSERT INTO test_cases (
            project_id, requirement_id, title,
            preconditions, test_steps, test_data,
            expected_result, status, test_type,
            priority, review_status, acceptance_criterion_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, requirement_id,
            "Verify invalid login",
            "User account exists",
            '["Open login page", "Enter invalid credentials"]',
            "Invalid user",
            "Login is rejected",
            "draft",
            "negative",
            "medium",
            "rejected",
            criterion_id
        )
    )

    conn.commit()
    conn.close()

    with TestClient(app) as client:
        response = client.get(
            f"/api/projects/1/test-cases/"
            f"?requirement_id={requirement_id}&review_status=pending"
        )

    assert response.status_code == 200

    data = response.json()

    assert data["project_id"] == 1
    assert data["count"] == 1
    assert len(data["test_cases"]) == 1

    test_case = data["test_cases"][0]

    assert test_case["title"] == "Verify valid login"
    assert test_case["review_status"] == "pending"
    assert test_case["requirement_key"] == "REQ-LIST-001"
    assert test_case["criterion_key"] == "REQ-LIST-001-AC-001"
    assert test_case["acceptance_criterion"] == (
        "Valid credentials allow login."
    )
    assert test_case["test_steps"] == [
        "Open login page",
        "Enter valid credentials"
    ]

def test_test_case_approval_updates_status_and_saves_history(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO test_cases (
            project_id, title, status, test_type,
            priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            1,
            "Verify successful login",
            "draft",
            "positive",
            "high",
            "pending"
        )
    )

    test_case_id = cursor.lastrowid
    conn.commit()
    conn.close()

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/1/test-cases/{test_case_id}/review",
            json={
                "decision": "approved",
                "reviewer": "QA Reviewer",
                "comment": "Test case verified successfully."
            }
        )

        assert response.status_code == 200

        data = response.json()

        assert data["test_case_id"] == test_case_id
        assert data["review_status"] == "approved"
        assert data["reviewer"] == "QA Reviewer"

        history_response = client.get(
            f"/api/projects/1/test-cases/"
            f"{test_case_id}/review-history"
        )

    assert history_response.status_code == 200

    history = history_response.json()

    assert history["count"] == 1

    review = history["review_history"][0]

    assert review["test_case_id"] == test_case_id
    assert review["decision"] == "approved"
    assert review["reviewer"] == "QA Reviewer"
    assert review["comment"] == "Test case verified successfully."

    conn = sqlite3.connect(isolated_db)
    conn.row_factory = sqlite3.Row

    saved_case = conn.execute(
        """
        SELECT review_status, reviewer, review_comment
        FROM test_cases
        WHERE id = ?
        """,
        (test_case_id,)
    ).fetchone()

    conn.close()

    assert saved_case["review_status"] == "approved"
    assert saved_case["reviewer"] == "QA Reviewer"
    assert saved_case["review_comment"] == (
        "Test case verified successfully."
    )

def test_test_case_rejection_requires_comment(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO test_cases (
            project_id, title, status, test_type,
            priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            1,
            "Verify invalid login",
            "draft",
            "negative",
            "medium",
            "pending"
        )
    )

    test_case_id = cursor.lastrowid
    conn.commit()
    conn.close()

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/1/test-cases/{test_case_id}/review",
            json={
                "decision": "rejected",
                "reviewer": "QA Reviewer",
                "comment": "   "
            }
        )

    assert response.status_code == 422

    conn = sqlite3.connect(isolated_db)
    conn.row_factory = sqlite3.Row

    saved_case = conn.execute(
        """
        SELECT review_status, reviewer, review_comment
        FROM test_cases
        WHERE id = ?
        """,
        (test_case_id,)
    ).fetchone()

    history_count = conn.execute(
        """
        SELECT COUNT(*)
        FROM test_case_reviews
        WHERE test_case_id = ?
        """,
        (test_case_id,)
    ).fetchone()[0]

    conn.close()

    assert saved_case["review_status"] == "pending"
    assert saved_case["reviewer"] is None
    assert saved_case["review_comment"] is None
    assert history_count == 0

def test_test_case_rejection_saves_comment_and_history(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO test_cases (
            project_id, title, status, test_type,
            priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            1,
            "Verify invalid login",
            "draft",
            "negative",
            "medium",
            "pending"
        )
    )

    test_case_id = cursor.lastrowid
    conn.commit()
    conn.close()

    rejection_comment = "Expected result is incomplete."

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/1/test-cases/{test_case_id}/review",
            json={
                "decision": "rejected",
                "reviewer": "QA Reviewer",
                "comment": rejection_comment
            }
        )

        assert response.status_code == 200
        assert response.json()["review_status"] == "rejected"

        history_response = client.get(
            f"/api/projects/1/test-cases/"
            f"{test_case_id}/review-history"
        )

    assert history_response.status_code == 200

    history = history_response.json()

    assert history["count"] == 1

    review = history["review_history"][0]

    assert review["decision"] == "rejected"
    assert review["reviewer"] == "QA Reviewer"
    assert review["comment"] == rejection_comment

    conn = sqlite3.connect(isolated_db)
    conn.row_factory = sqlite3.Row

    saved_case = conn.execute(
        """
        SELECT review_status, reviewer, review_comment
        FROM test_cases
        WHERE id = ?
        """,
        (test_case_id,)
    ).fetchone()

    conn.close()

    assert saved_case["review_status"] == "rejected"
    assert saved_case["reviewer"] == "QA Reviewer"
    assert saved_case["review_comment"] == rejection_comment


def test_test_case_cannot_be_reviewed_twice(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO test_cases (
            project_id, title, status, test_type,
            priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            1,
            "Verify user login",
            "draft",
            "positive",
            "medium",
            "pending"
        )
    )

    test_case_id = cursor.lastrowid
    conn.commit()
    conn.close()

    review_payload = {
        "decision": "approved",
        "reviewer": "QA Reviewer",
        "comment": "Test case verified."
    }

    with TestClient(app) as client:
        first_response = client.post(
            f"/api/projects/1/test-cases/{test_case_id}/review",
            json=review_payload
        )

        second_response = client.post(
            f"/api/projects/1/test-cases/{test_case_id}/review",
            json=review_payload
        )

        history_response = client.get(
            f"/api/projects/1/test-cases/"
            f"{test_case_id}/review-history"
        )

    assert first_response.status_code == 200
    assert second_response.status_code == 409
    assert history_response.status_code == 200
    assert history_response.json()["count"] == 1


def test_test_case_review_rejects_wrong_project(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO test_cases (
            project_id, title, status, test_type,
            priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            1,
            "Verify project access",
            "draft",
            "positive",
            "medium",
            "pending"
        )
    )

    test_case_id = cursor.lastrowid
    conn.commit()
    conn.close()

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/999/test-cases/{test_case_id}/review",
            json={
                "decision": "approved",
                "reviewer": "QA Reviewer",
                "comment": "Verified."
            }
        )

    assert response.status_code == 404

    conn = sqlite3.connect(isolated_db)
    conn.row_factory = sqlite3.Row

    saved_case = conn.execute(
        """
        SELECT review_status, reviewer
        FROM test_cases
        WHERE id = ?
        """,
        (test_case_id,)
    ).fetchone()

    history_count = conn.execute(
        """
        SELECT COUNT(*)
        FROM test_case_reviews
        WHERE test_case_id = ?
        """,
        (test_case_id,)
    ).fetchone()[0]

    conn.close()

    assert saved_case["review_status"] == "pending"
    assert saved_case["reviewer"] is None
    assert history_count == 0

def test_rtm_coverage_report_separates_generated_and_approved(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    # A second project verifies project-level isolation.
    conn.execute(
        "INSERT INTO projects (id, name) VALUES (2, ?)",
        ("Another Project",)
    )

    requirements = [
        (1, 1, "REQ-001", "Login requirement", "approved"),
        (2, 1, "REQ-002", "Booking requirement", "approved"),
        (3, 1, "REQ-003", "Pending requirement", "pending"),
        (4, 1, "REQ-004", "Rejected requirement", "rejected"),
        (5, 2, "REQ-005", "Other project requirement", "approved"),
    ]

    conn.executemany("""
        INSERT INTO extracted_requirements (
            id, project_id, requirement_key, title, review_status
        )
        VALUES (?, ?, ?, ?, ?)
    """, requirements)

    criteria = [
        (101, 1, "AC-001", "Valid login"),
        (102, 1, "AC-002", "Invalid login"),
        (201, 2, "AC-003", "Booking confirmation"),
        (301, 3, "AC-004", "Pending criterion"),
        (501, 5, "AC-005", "Other project criterion"),
    ]

    conn.executemany("""
        INSERT INTO acceptance_criteria (
            id, requirement_id, criterion_key, description
        )
        VALUES (?, ?, ?, ?)
    """, criteria)

    test_cases = [
        (1, 1, 1, 101, "Draft login test", "pending"),
        (2, 1, 2, 201, "Approved booking test", "approved"),
        (3, 2, 5, 501, "Other project test", "approved"),
    ]

    conn.executemany("""
        INSERT INTO test_cases (
            id,
            project_id,
            requirement_id,
            acceptance_criterion_id,
            title,
            review_status
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """, test_cases)

    conn.commit()
    conn.close()

    client = TestClient(app)

    response = client.get(
        "/api/projects/1/test-cases/rtm-coverage"
    )

    assert response.status_code == 200

    data = response.json()
    summary = data["summary"]

    assert summary["total_requirements"] == 4
    assert summary["in_scope_requirements"] == 2

    assert summary["requirements_with_test_cases"] == 2
    assert summary["requirements_with_approved_test_cases"] == 1

    assert summary["generated_requirement_coverage_percent"] == 100.0
    assert summary["approved_requirement_coverage_percent"] == 50.0

    assert summary["acceptance_criteria_count"] == 3
    assert summary["acceptance_criteria_with_test_cases"] == 2
    assert summary["acceptance_criteria_with_approved_test_cases"] == 1

    assert summary["generated_acceptance_criteria_coverage_percent"] == 66.67
    assert summary["approved_acceptance_criteria_coverage_percent"] == 33.33

    assert [
        item["requirement_key"]
        for item in data["requirements_without_approved_test_cases"]
    ] == ["REQ-001"]

    assert [
        item["criterion_key"]
        for item in data["acceptance_criteria_without_test_cases"]
    ] == ["AC-002"]
@pytest.mark.parametrize(
    ("error_type", "expected_status"),
    [
        (requirements_router.DocumentTooLargeError, 413),
        (requirements_router.LLMConfigurationError, 500),
        (requirements_router.LLMUnavailableError, 503),
        (requirements_router.LLMResponseError, 502),
        (requirements_router.RequirementNormalizationError, 422),
    ],
)
def test_requirement_extraction_maps_normalization_errors(
    monkeypatch,
    isolated_db,
    error_type,
    expected_status,
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirements_router,
        "get_connection",
        test_connection,
    )

    def raise_extraction_error(_text):
        raise error_type("Simulated extraction failure")

    monkeypatch.setattr(
        requirements_router,
        "normalize_requirements",
        raise_extraction_error,
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/projects/1/requirements/extract/1"
        )

    assert response.status_code == expected_status
    assert response.json()["detail"] == "Simulated extraction failure"

    conn = sqlite3.connect(isolated_db)
    requirement_count = conn.execute(
        "SELECT COUNT(*) FROM extracted_requirements"
    ).fetchone()[0]
    criterion_count = conn.execute(
        "SELECT COUNT(*) FROM acceptance_criteria"
    ).fetchone()[0]
    conn.close()

    assert requirement_count == 0
    assert criterion_count == 0

def test_requirement_extraction_returns_422_when_no_requirements_found(
    monkeypatch,
    isolated_db,
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirements_router,
        "get_connection",
        test_connection,
    )

    monkeypatch.setattr(
        requirements_router,
        "normalize_requirements",
        lambda _text: {
            "requirements": [],
            "extraction_method": "ollama",
            "warnings": [],
        },
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/projects/1/requirements/extract/1"
        )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "No requirements could be extracted from the document."
    )

    conn = sqlite3.connect(isolated_db)
    count = conn.execute(
        "SELECT COUNT(*) FROM extracted_requirements"
    ).fetchone()[0]
    conn.close()

    assert count == 0


@pytest.mark.parametrize(
    ("project_id", "document_id"),
    [
        (1, 999),
        (999, 1),
    ],
)
def test_requirement_extraction_rejects_missing_or_foreign_document(
    monkeypatch,
    isolated_db,
    project_id,
    document_id,
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirements_router,
        "get_connection",
        test_connection,
    )

    normalizer_called = False

    def unexpected_normalizer_call(_text):
        nonlocal normalizer_called
        normalizer_called = True
        raise AssertionError("Normalizer must not run for an invalid document.")

    monkeypatch.setattr(
        requirements_router,
        "normalize_requirements",
        unexpected_normalizer_call,
    )

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/{project_id}/requirements/extract/{document_id}"
        )

    assert response.status_code == 404
    assert response.json()["detail"] == "Document not found in this project"
    assert normalizer_called is False

def test_reextraction_rolls_back_earlier_requirement_updates_on_conflict(
    monkeypatch,
    isolated_db,
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        requirements_router,
        "get_connection",
        test_connection,
    )

    extraction = {
        "requirements": [
            {
                "requirement_key": "REQ-001",
                "title": "Original Login",
                "description": "Original login description.",
                "priority": "high",
                "acceptance_criteria": [
                    "Login accepts valid credentials."
                ],
            },
            {
                "requirement_key": "REQ-002",
                "title": "Original Password Reset",
                "description": "Original password reset description.",
                "priority": "medium",
                "acceptance_criteria": [
                    "Password reset sends a verification email."
                ],
            },
        ],
        "extraction_method": "ollama",
        "warnings": [],
    }

    monkeypatch.setattr(
        requirements_router,
        "normalize_requirements",
        lambda _text: extraction,
    )

    with TestClient(app) as client:
        first = client.post(
            "/api/projects/1/requirements/extract/1"
        )

        assert first.status_code == 200

        conn = sqlite3.connect(isolated_db)
        conn.row_factory = sqlite3.Row

        second_requirement = conn.execute(
            """
            SELECT id
            FROM extracted_requirements
            WHERE requirement_key = 'REQ-002'
            """
        ).fetchone()

        linked_criterion = conn.execute(
            """
            SELECT id
            FROM acceptance_criteria
            WHERE requirement_id = ?
            """,
            (second_requirement["id"],),
        ).fetchone()

        conn.execute(
            """
            INSERT INTO test_cases (
                project_id,
                requirement_id,
                title,
                acceptance_criterion_id
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                1,
                second_requirement["id"],
                "Verify password reset",
                linked_criterion["id"],
            ),
        )

        conn.commit()
        conn.close()

        # First requirement would be updated before the second
        # requirement triggers the linked-criterion conflict.
        extraction["requirements"][0]["title"] = "Modified Login"

        extraction["requirements"][1]["acceptance_criteria"][0] = (
            "Password reset sends an SMS verification code."
        )

        response = client.post(
            "/api/projects/1/requirements/extract/1"
        )

    assert response.status_code == 409

    conn = sqlite3.connect(isolated_db)
    conn.row_factory = sqlite3.Row

    first_requirement = conn.execute(
        """
        SELECT title, description
        FROM extracted_requirements
        WHERE requirement_key = 'REQ-001'
        """
    ).fetchone()

    second_criterion = conn.execute(
        """
        SELECT description
        FROM acceptance_criteria
        WHERE id = ?
        """,
        (linked_criterion["id"],),
    ).fetchone()

    conn.close()

    assert first_requirement["title"] == "Original Login"
    assert first_requirement["description"] == "Original login description."
    assert second_criterion["description"] == (
        "Password reset sends a verification email."
    )

def test_generation_rolls_back_all_cases_when_later_case_fails(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-ATOMIC-001",
            "User Login",
            "Users can log in.",
            "high",
            "approved"
        )
    )

    requirement_id = cursor.lastrowid

    criterion_cursor = conn.execute(
        """
        INSERT INTO acceptance_criteria (
            requirement_id, criterion_key, description
        )
        VALUES (?, ?, ?)
        """,
        (
            requirement_id,
            "REQ-ATOMIC-001-AC-001",
            "Valid credentials allow login."
        )
    )
    criterion_id = criterion_cursor.lastrowid

    conn.commit()
    conn.close()

    generated_cases = [
        {
            "requirement_key": "REQ-ATOMIC-001",
            "criterion_key": "REQ-ATOMIC-001-AC-001",
            "criterion_id": criterion_id,
            "scenario_code": "login.atomicity.first",
            "title": "Verify successful login",
            "test_type": "positive",
            "priority": "high",
            "preconditions": "User account exists.",
            "test_steps": ["Open login page.", "Enter valid credentials."],
            "test_data": "Valid test account",
            "expected_result": "Login succeeds."
        },
        {
            "requirement_key": "REQ-ATOMIC-001",
            "criterion_key": "REQ-ATOMIC-001-AC-001",
            "criterion_id": criterion_id,
            "scenario_code": "login.atomicity.second",
            # Intentionally missing title to trigger a processing failure.
            "test_type": "positive",
            "priority": "high",
            "preconditions": "User account exists.",
            "test_steps": ["Open login page."],
            "test_data": "Valid test account",
            "expected_result": "Login succeeds."
        }
    ]

    monkeypatch.setattr(
        test_cases_router,
        "generate_test_cases",
        lambda requirement, criteria: generated_cases
    )

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            f"/api/projects/1/test-cases/generate/{requirement_id}"
        )

    assert response.status_code == 500

    conn = sqlite3.connect(isolated_db)

    count = conn.execute(
        """
        SELECT COUNT(*)
        FROM test_cases
        WHERE project_id = 1 AND requirement_id = ?
        """,
        (requirement_id,)
    ).fetchone()[0]

    conn.close()

    assert count == 0


def test_generation_rejects_requirement_without_acceptance_criteria(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-NO-AC-001",
            "User Login",
            "Users can log in.",
            "high",
            "approved"
        )
    )

    requirement_id = cursor.lastrowid

    conn.commit()
    conn.close()

    generator_calls = []

    def fake_generator(requirement, criteria):
        generator_calls.append((requirement, criteria))
        return []

    monkeypatch.setattr(
        test_cases_router,
        "generate_test_cases",
        fake_generator
    )

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/1/test-cases/generate/{requirement_id}"
        )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "No acceptance criteria found for this requirement."
    )

    assert generator_calls == []

    conn = sqlite3.connect(isolated_db)

    count = conn.execute(
        """
        SELECT COUNT(*)
        FROM test_cases
        WHERE requirement_id = ?
        """,
        (requirement_id,)
    ).fetchone()[0]

    conn.close()

    assert count == 0


def test_generation_does_not_insert_duplicate_cases_in_same_response(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-DUP-001",
            "User Login",
            "Users can log in.",
            "high",
            "approved"
        )
    )

    requirement_id = cursor.lastrowid

    criterion_cursor = conn.execute(
        """
        INSERT INTO acceptance_criteria (
            requirement_id, criterion_key, description
        )
        VALUES (?, ?, ?)
        """,
        (
            requirement_id,
            "REQ-DUP-001-AC-001",
            "Valid credentials allow login."
        )
    )
    criterion_id = criterion_cursor.lastrowid

    conn.commit()
    conn.close()

    duplicate_case = {
        "requirement_key": "REQ-DUP-001",
        "criterion_key": "REQ-DUP-001-AC-001",
        "criterion_id": criterion_id,
        "scenario_code": "login.valid_credentials",
        "title": "Verify successful login",
        "test_type": "positive",
        "priority": "high",
        "preconditions": "User account exists.",
        "test_steps": ["Open login page.", "Enter valid credentials."],
        "test_data": "Valid test account",
        "expected_result": "Login succeeds."
    }

    monkeypatch.setattr(
        test_cases_router,
        "generate_test_cases",
        lambda requirement, criteria: [
            duplicate_case,
            duplicate_case.copy()
        ]
    )

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/1/test-cases/generate/{requirement_id}"
        )

    assert response.status_code == 200

    data = response.json()

    assert data["generated_count"] == 2
    assert data["inserted_count"] == 1
    assert data["updated_count"] == 0
    assert data["skipped_count"] == 1

    conn = sqlite3.connect(isolated_db)

    count = conn.execute(
        """
        SELECT COUNT(*)
        FROM test_cases
        WHERE requirement_id = ?
          AND acceptance_criterion_id = (
              SELECT id
              FROM acceptance_criteria
              WHERE requirement_id = ?
          )
          AND scenario_key = 'v1:login.valid_credentials'
        """,
        (requirement_id, requirement_id)
    ).fetchone()[0]

    conn.close()

    assert count == 1

def test_same_scenario_code_on_different_criteria_creates_distinct_cases(
    monkeypatch,
    isolated_db
):
    @contextmanager
    def test_connection():
        conn = sqlite3.connect(isolated_db)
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

    monkeypatch.setattr(
        test_cases_router,
        "get_connection",
        test_connection
    )

    conn = sqlite3.connect(isolated_db)

    cursor = conn.execute(
        """
        INSERT INTO extracted_requirements (
            project_id, document_id, requirement_key,
            title, description, priority, review_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1, 1, "REQ-COMPOSITE-001",
            "User Login",
            "Users can log in.",
            "high",
            "approved"
        )
    )
    requirement_id = cursor.lastrowid

    criterion_ids = []

    for criterion_key, description in [
        (
            "REQ-COMPOSITE-001-AC-001",
            "Valid credentials allow login."
        ),
        (
            "REQ-COMPOSITE-001-AC-002",
            "Successful login redirects to dashboard."
        )
    ]:
        criterion_cursor = conn.execute(
            """
            INSERT INTO acceptance_criteria (
                requirement_id, criterion_key, description
            )
            VALUES (?, ?, ?)
            """,
            (requirement_id, criterion_key, description)
        )
        criterion_ids.append(criterion_cursor.lastrowid)

    conn.commit()
    conn.close()

    generated_cases = []

    for index, criterion_id in enumerate(criterion_ids, start=1):
        generated_cases.append({
            "requirement_key": "REQ-COMPOSITE-001",
            "criterion_key": f"REQ-COMPOSITE-001-AC-00{index}",
            "criterion_id": criterion_id,
            "scenario_code": "login.valid_credentials",
            "title": f"Verify login scenario for criterion {index}",
            "test_type": "positive",
            "priority": "high",
            "preconditions": "User account exists.",
            "test_steps": ["Open login page.", "Enter valid credentials."],
            "test_data": "Valid test account",
            "expected_result": "Login succeeds."
        })

    monkeypatch.setattr(
        test_cases_router,
        "generate_test_cases",
        lambda requirement, criteria: generated_cases
    )

    with TestClient(app) as client:
        response = client.post(
            f"/api/projects/1/test-cases/generate/{requirement_id}"
        )

    assert response.status_code == 200

    data = response.json()

    assert data["generated_count"] == 2
    assert data["inserted_count"] == 2
    assert data["updated_count"] == 0
    assert data["skipped_count"] == 0

    conn = sqlite3.connect(isolated_db)

    rows = conn.execute(
        """
        SELECT acceptance_criterion_id, scenario_key
        FROM test_cases
        WHERE requirement_id = ?
        ORDER BY acceptance_criterion_id
        """,
        (requirement_id,)
    ).fetchall()

    conn.close()

    assert len(rows) == 2
    assert [row[0] for row in rows] == criterion_ids
    assert all(
        row[1] == "v1:login.valid_credentials"
        for row in rows
    )


