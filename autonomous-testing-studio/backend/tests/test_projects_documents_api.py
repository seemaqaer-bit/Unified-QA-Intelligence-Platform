import sqlite3

import pytest
from fastapi.testclient import TestClient

import backend.database as database
import backend.main as main
import backend.routers.documents as documents


@pytest.fixture
def api_client(monkeypatch, tmp_path):
    test_db_path = tmp_path / "project_documents_test.db"
    upload_dir = tmp_path / "uploads"

    monkeypatch.setattr(database, "DB_PATH", test_db_path)
    monkeypatch.setattr(documents, "UPLOAD_DIR", upload_dir)

    # The migration modules with direct SQLite paths must use the same DB.
    import backend.migrate_requirement_reviews as requirement_reviews
    import backend.migrate_test_case_reviews as test_case_reviews
    import backend.migrate_test_case_review_history as review_history
    import backend.migrate_test_case_traceability as traceability
    import backend.migrate_javascript_scripts as javascript_scripts
    import backend.migrate_javascript_execution_metadata as javascript_metadata

    for module in (
        requirement_reviews,
        test_case_reviews,
        review_history,
        traceability,
        javascript_scripts,
        javascript_metadata,
    ):
        monkeypatch.setattr(module, "DB_PATH", test_db_path)

    monkeypatch.setattr(
        javascript_metadata,
        "BACKUP_PATH",
        tmp_path / "javascript_metadata_backup.db",
    )

    with TestClient(main.app) as client:
        yield client, test_db_path, upload_dir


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
