import sqlite3

import pytest
from fastapi.testclient import TestClient

import backend.database as database
import backend.main as main
import backend.routers.documents as documents
import backend.auth.rate_limit as rate_limit

from backend.auth.config import AUTH_SETTINGS
from backend.auth.password import hash_password
from backend.auth.config import AUTH_SETTINGS
from backend.auth.password import hash_password




@pytest.fixture
def api_client(monkeypatch, tmp_path):
    test_db_path = tmp_path / "project_documents_test.db"
    upload_dir = tmp_path / "uploads"

    # Redirect all migrations that use direct SQLite paths.
    import backend.migrate_requirement_reviews as requirement_reviews
    import backend.migrate_test_case_reviews as test_case_reviews
    import backend.migrate_test_case_review_history as review_history
    import backend.migrate_test_case_traceability as traceability
    import backend.migrate_javascript_scripts as javascript_scripts
    import backend.migrate_javascript_execution_metadata as javascript_metadata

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
        tmp_path / "javascript_metadata_backup.db",
    )

    monkeypatch.setattr(database, "DB_PATH", test_db_path)
    monkeypatch.setattr(documents, "UPLOAD_DIR", upload_dir)

    # Test-only rate-limit secret.
    monkeypatch.setattr(
        rate_limit,
        "_get_secret",
        lambda: b"test-only-login-rate-limit-secret-123456",
    )

    with TestClient(main.app) as client:

        # Application lifespan initializes only the temporary database.
        admin_password = "StrongTestPassword!123"

        with sqlite3.connect(test_db_path) as conn:
            conn.execute(
                """
                INSERT INTO users (
                    email,
                    password_hash,
                    display_name,
                    is_active,
                    is_platform_admin
                )
                VALUES (?, ?, ?, 1, 1)
                """,
                (
                    "admin@example.com",
                    hash_password(admin_password),
                    "Test Admin",
                ),
            )
            conn.commit()

        # Authenticate the test Admin.
        login_response = client.post(
            "/api/auth/login",
            json={
                "email": "admin@example.com",
                "password": admin_password,
            },
        )

        assert login_response.status_code == 200, login_response.text

        csrf_token = login_response.json()["csrf_token"]
        assert csrf_token

        # Include CSRF token in subsequent requests.
        client.headers.update({
            AUTH_SETTINGS.csrf_header_name: csrf_token,
        })

        yield client, test_db_path, upload_dir

def create_user(
    db_path,
    email,
    is_platform_admin=False,
    display_name=None,
):
    password = "StrongTestPassword!123"

    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO users (
                email,
                password_hash,
                display_name,
                is_active,
                is_platform_admin
            )
            VALUES (?, ?, ?, 1, ?)
            """,
            (
                email,
                hash_password(password),
                display_name or email,
                1 if is_platform_admin else 0,
            ),
        )
        conn.commit()
        user_id = cursor.lastrowid

    return {
        "user_id": user_id,
        "email": email,
        "password": password,
    }


def login_user(client, user):
    response = client.post(
        "/api/auth/login",
        json={
            "email": user["email"],
            "password": user["password"],
        },
    )

    assert response.status_code == 200, response.text

    csrf_token = response.json()["csrf_token"]

    client.headers.update({
        AUTH_SETTINGS.csrf_header_name: csrf_token,
    })

    return response

def create_project(client, name="E2E Project"):
    response = client.post(
        "/api/projects/",
        json={
            "name": name,
            "application_url": "https://example.com",
            "environment": "test",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_project_create_list_and_get(api_client):
    client, db_path, _ = api_client

    project = create_project(client)

    assert project["id"] > 0
    assert project["name"] == "E2E Project"
    assert project["application_url"] == "https://example.com/"
    assert project["environment"] == "test"

    list_response = client.get("/api/projects/")
    assert list_response.status_code == 200
    assert any(item["id"] == project["id"] for item in list_response.json())

    detail_response = client.get(f"/api/projects/{project['id']}")
    assert detail_response.status_code == 200
    assert detail_response.json()["name"] == "E2E Project"

    missing_response = client.get("/api/projects/999999")
    assert missing_response.status_code == 404

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT name, environment FROM projects WHERE id = ?",
            (project["id"],),
        ).fetchone()

    assert row == ("E2E Project", "test")


def test_project_creation_validates_input(api_client):
    client, _, _ = api_client

    short_name = client.post(
        "/api/projects/",
        json={"name": "A"},
    )
    assert short_name.status_code == 422

    invalid_url = client.post(
        "/api/projects/",
        json={
            "name": "Invalid URL Project",
            "application_url": "not-a-url",
        },
    )
    assert invalid_url.status_code == 422


def test_upload_txt_and_list_project_documents(api_client):
    client, db_path, upload_dir = api_client
    project = create_project(client, "Document E2E Project")

    content = (
        "Requirement: The user must be able to sign in.\n"
        "Acceptance Criteria: Valid credentials allow access."
    )

    upload_response = client.post(
        f"/api/projects/{project['id']}/documents/upload",
        files={
            "file": (
                "login-requirements.txt",
                content.encode("utf-8"),
                "text/plain",
            )
        },
    )

    assert upload_response.status_code == 200, upload_response.text
    uploaded = upload_response.json()

    assert uploaded["project_id"] == project["id"]
    assert uploaded["file_name"] == "login-requirements.txt"
    assert uploaded["file_type"] == "txt"
    assert uploaded["processing_status"] == "processed"
    assert uploaded["extracted_character_count"] == len(content)
    assert uploaded["message"] == (
        "Document uploaded and text extracted successfully"
    )

    stored_files = list((upload_dir / str(project["id"])).glob("*.txt"))
    assert len(stored_files) == 1
    assert stored_files[0].read_text(encoding="utf-8") == content

    list_response = client.get(
        f"/api/projects/{project['id']}/documents/"
    )
    assert list_response.status_code == 200

    listing = list_response.json()
    assert listing["project_id"] == project["id"]
    assert listing["total_documents"] == 1
    assert listing["documents"][0]["id"] == uploaded["id"]
    assert listing["documents"][0]["file_name"] == "login-requirements.txt"

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT project_id, file_name, file_type,
                   extracted_text, processing_status
            FROM requirement_documents
            WHERE id = ?
            """,
            (uploaded["id"],),
        ).fetchone()

    assert row == (
        project["id"],
        "login-requirements.txt",
        "txt",
        content,
        "processed",
    )


def test_document_upload_rejects_unsupported_extension(api_client):
    client, _, upload_dir = api_client
    project = create_project(client, "Invalid File Project")

    response = client.post(
        f"/api/projects/{project['id']}/documents/upload",
        files={
            "file": (
                "payload.exe",
                b"not an accepted document",
                "application/octet-stream",
            )
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Only PDF, DOCX and TXT files are supported"
    )
    remaining_files = [
        item for item in upload_dir.rglob("*") if item.is_file()
    ] if upload_dir.exists() else []

    assert remaining_files == []


def test_document_upload_rejects_empty_file(api_client):
    client, _, upload_dir = api_client
    project = create_project(client, "Empty File Project")

    response = client.post(
        f"/api/projects/{project['id']}/documents/upload",
        files={
            "file": (
                "empty.txt",
                b"",
                "text/plain",
            )
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Uploaded document is empty"
    remaining_files = [
        item for item in upload_dir.rglob("*") if item.is_file()
    ] if upload_dir.exists() else []

    assert remaining_files == []


def test_document_upload_and_listing_reject_missing_project(api_client):
    client, _, upload_dir = api_client

    upload_response = client.post(
        "/api/projects/999999/documents/upload",
        files={
            "file": (
                "requirements.txt",
                b"Some requirement text",
                "text/plain",
            )
        },
    )

    assert upload_response.status_code == 404
    assert upload_response.json()["detail"] == "Project not found"

    list_response = client.get(
        "/api/projects/999999/documents/"
    )
    assert list_response.status_code == 404
    assert list_response.json()["detail"] == "Project not found"

    remaining_files = [
        item for item in upload_dir.rglob("*") if item.is_file()
    ] if upload_dir.exists() else []

    assert remaining_files == []

def test_project_list_requires_authentication(api_client):
    client, _, _ = api_client

    # Remove the Admin session cookie.
    client.cookies.delete(AUTH_SETTINGS.session_cookie_name)

    response = client.get("/api/projects/")

    assert response.status_code == 401


def test_non_admin_cannot_create_project(api_client):
    client, db_path, _ = api_client

    qa_user = create_user(
        db_path,
        email="qa.engineer@example.com",
        display_name="QA Engineer",
    )

    login_user(client, qa_user)

    response = client.post(
        "/api/projects/",
        json={
            "name": "Unauthorized Project",
            "application_url": "https://example.com",
            "environment": "test",
        },
    )

    assert response.status_code == 403

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM projects WHERE name = ?",
            ("Unauthorized Project",),
        ).fetchone()

    assert row[0] == 0
def test_non_admin_sees_only_active_membership_projects(api_client):
    client, db_path, _ = api_client

    # Create two projects as the Admin.
    active_project = create_project(
        client,
        "Active Membership Project",
    )
    inactive_project = create_project(
        client,
        "Inactive Membership Project",
    )

    # Create a QA Engineer account.
    qa_user = create_user(
        db_path,
        email="membership.qa@example.com",
        display_name="Membership QA",
    )

    # Assign one active and one inactive membership.
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO project_memberships (
                project_id,
                user_id,
                role,
                status
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                active_project["id"],
                qa_user["user_id"],
                "qa_engineer",
                "active",
            ),
        )

        conn.execute(
            """
            INSERT INTO project_memberships (
                project_id,
                user_id,
                role,
                status
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                inactive_project["id"],
                qa_user["user_id"],
                "qa_engineer",
                "inactive",
            ),
        )

        conn.commit()

    # Authenticate as QA Engineer.
    login_user(client, qa_user)

    response = client.get("/api/projects/")

    assert response.status_code == 200

    visible_ids = {
        project["id"] for project in response.json()
    }

    assert active_project["id"] in visible_ids
    assert inactive_project["id"] not in visible_ids
def test_admin_can_view_all_projects(api_client):
    client, _, _ = api_client

    project_one = create_project(client, "Admin Project One")
    project_two = create_project(client, "Admin Project Two")

    response = client.get("/api/projects/")

    assert response.status_code == 200

    visible_ids = {
        project["id"] for project in response.json()
    }

    assert project_one["id"] in visible_ids
    assert project_two["id"] in visible_ids
def test_non_member_cannot_view_project_details(api_client):
    client, db_path, _ = api_client

    project = create_project(
        client,
        "Restricted Project",
    )

    qa_user = create_user(
        db_path,
        email="nonmember.qa@example.com",
        display_name="Non Member QA",
    )

    login_user(client, qa_user)

    response = client.get(
        f"/api/projects/{project['id']}"
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "Active project membership required."
    )
def test_admin_cannot_create_project_without_csrf(api_client):
    client, _, _ = api_client

    client.headers.pop(
        AUTH_SETTINGS.csrf_header_name,
        None,
    )

    response = client.post(
        "/api/projects/",
        json={
            "name": "CSRF Missing Project",
            "application_url": "https://example.com",
            "environment": "test",
        },
    )

    assert response.status_code == 403