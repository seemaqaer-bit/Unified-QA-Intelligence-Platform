
from fastapi import APIRouter, Depends, HTTPException
from backend.auth.dependencies import (
    require_csrf,
    require_project_permission,
)
from backend.auth.permissions import Permissions

from backend.database import get_connection
from backend.services.intelligent_requirement_normalizer import (
    normalize_requirements,
    RequirementNormalizationError,
    LLMConfigurationError,
    LLMUnavailableError,
    LLMResponseError,
    DocumentTooLargeError,
)

router = APIRouter(
    prefix="/api/projects/{project_id}/requirements",
    tags=["Requirement Intelligence"]
)


@router.post(
    "/extract/{document_id}",
    dependencies=[
        Depends(require_csrf),
        Depends(
            require_project_permission(
                Permissions.REQUIREMENT_CREATE
            )
        ),
        Depends(
            require_project_permission(
                Permissions.REQUIREMENT_EDIT
            )
        ),
    ],
)
def extract_and_save_requirements(project_id: int, document_id: int):

    with get_connection() as conn:

        document = conn.execute(
            """
            SELECT id, extracted_text
            FROM requirement_documents
            WHERE id = ? AND project_id = ?
            """,
            (document_id, project_id)
        ).fetchone()

        if document is None:
            raise HTTPException(
                status_code=404,
                detail="Document not found in this project"
            )

        try:
            extraction_result = normalize_requirements(
                document["extracted_text"]
            )

            extracted = extraction_result["requirements"]

        except DocumentTooLargeError as exc:
            raise HTTPException(
                status_code=413,
                detail=str(exc)
            ) from exc

        except LLMConfigurationError as exc:
            raise HTTPException(
                status_code=500,
                detail=str(exc)
            ) from exc

        except LLMUnavailableError as exc:
            raise HTTPException(
                status_code=503,
                detail=str(exc)
            ) from exc

        except LLMResponseError as exc:
            raise HTTPException(
                status_code=502,
                detail=str(exc)
            ) from exc

        except RequirementNormalizationError as exc:
            raise HTTPException(
                status_code=422,
                detail=str(exc)
            ) from exc

        if not extracted:
            raise HTTPException(
                status_code=422,
                detail="No requirements could be extracted from the document."
            )

        saved_requirements = []

        for item in extracted:

            existing = conn.execute(
                    """
                    SELECT id, title, description, priority
                    FROM extracted_requirements
                    WHERE project_id = ?
                    AND document_id = ?
                    AND (
                        (
                            ? IS NOT NULL
                            AND requirement_key = ?
                        )
                        OR
                        (
                            ? IS NULL
                            AND requirement_key IS NULL
                            AND TRIM(COALESCE(title, '')) = ?
                            AND TRIM(COALESCE(description, '')) = ?
                        )
                    )
                    """,
                    (
                        project_id,
                        document_id,
                        item["requirement_key"],
                        item["requirement_key"],
                        item["requirement_key"],
                        item["title"].strip(),
                        item["description"].strip()
                    )
                ).fetchone()

            if existing:

                # Existing requirement: preserve its ID.
                requirement_id = existing["id"]

                old_criteria = conn.execute(
                    """
                    SELECT id, criterion_key, description
                    FROM acceptance_criteria
                    WHERE requirement_id = ?
                    """,
                    (requirement_id,)
                ).fetchall()

                old_by_key = {
                    row["criterion_key"]: row
                    for row in old_criteria
                }

                # Prepare new criteria.
                new_criteria = []

                for index, criterion in enumerate(
                    item["acceptance_criteria"],
                    start=1
                ):
                    if item["requirement_key"]:
                        criterion_key = (
                            f"{item['requirement_key']}-AC-{index:03d}"
                        )

                    elif (
                        index <= len(old_criteria)
                        and old_criteria[index - 1]["criterion_key"]
                    ):
                        # Preserve existing legacy keys.
                        criterion_key = (
                            old_criteria[index - 1]["criterion_key"]
                        )

                    else:
                        criterion_key = (
                            f"REQ-{requirement_id}-AC-{index:03d}"
                        )

                    new_criteria.append({
                        "criterion_key": criterion_key,
                        "description": criterion.strip()
                    })

                # Build lookup after all criteria have been prepared.
                new_by_key = {
                    criterion["criterion_key"]: criterion
                    for criterion in new_criteria
                }

                # Detect requirement content changes.
                content_changed = (
                    (existing["title"] or "").strip()
                    != (item["title"] or "").strip()
                    or (existing["description"] or "").strip()
                    != (item["description"] or "").strip()
                    or (existing["priority"] or "medium").strip().lower()
                    != (item["priority"] or "medium").strip().lower()
                )

                criteria_changed = (
                    set(old_by_key) != set(new_by_key)
                    or any(
                        old_by_key[key]["description"].strip()
                        != new_by_key[key]["description"]
                        for key in old_by_key
                        if key in new_by_key
                    )
                )

                # Protect criteria linked to test cases.
                for key, old in old_by_key.items():

                    new_match = new_by_key.get(key)

                    criterion_changed = (
                        new_match is None
                        or old["description"].strip()
                        != new_match["description"]
                    )

                    if criterion_changed:

                        linked_count = conn.execute(
                            """
                            SELECT COUNT(*) AS total
                            FROM test_cases
                            WHERE acceptance_criterion_id = ?
                            """,
                            (old["id"],)
                        ).fetchone()["total"]

                        if linked_count > 0:
                            raise HTTPException(
                                status_code=409,
                                detail=(
                                    f"Cannot change or remove criterion "
                                    f"{key}: it is linked to "
                                    f"{linked_count} test case(s). "
                                    f"Review or remap those test cases first."
                                )
                            )

                # Reset approval when requirement content changes.
                if content_changed or criteria_changed:

                    conn.execute(
                        """
                        UPDATE extracted_requirements
                        SET title = ?,
                            description = ?,
                            priority = ?,
                            review_status = 'pending'
                        WHERE id = ?
                        """,
                        (
                            item["title"],
                            item["description"],
                            item["priority"],
                            requirement_id
                        )
                    )

                # Remove obsolete criteria.
                for key, old in old_by_key.items():

                    if key not in new_by_key:

                        conn.execute(
                            """
                            DELETE FROM acceptance_criteria
                            WHERE id = ?
                            """,
                            (old["id"],)
                        )

                # Update existing criteria and insert new criteria.
                for key, criterion in new_by_key.items():

                    old = old_by_key.get(key)

                    if old:

                        if (
                            old["description"].strip()
                            != criterion["description"]
                        ):

                            conn.execute(
                                """
                                UPDATE acceptance_criteria
                                SET description = ?
                                WHERE id = ?
                                """,
                                (
                                    criterion["description"],
                                    old["id"]
                                )
                            )

                    else:

                        conn.execute(
                            """
                            INSERT INTO acceptance_criteria (
                                requirement_id,
                                criterion_key,
                                description
                            )
                            VALUES (?, ?, ?)
                            """,
                            (
                                requirement_id,
                                key,
                                criterion["description"]
                            )
                        )

            else:

                # New requirement: insert it only when no match exists.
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
                        project_id,
                        document_id,
                        item["requirement_key"],
                        item["title"],
                        item["description"],
                        item["priority"]
                    )
                )

                requirement_id = cursor.lastrowid

                for index, criterion in enumerate(
                    item["acceptance_criteria"],
                    start=1
                ):

                    conn.execute(
                        """
                        INSERT INTO acceptance_criteria (
                            requirement_id,
                            criterion_key,
                            description
                        )
                        VALUES (?, ?, ?)
                        """,
                        (
                            requirement_id,
                            (
                                f"{item['requirement_key']}-AC-{index:03d}"
                                if item["requirement_key"]
                                else f"REQ-{requirement_id}-AC-{index:03d}"
                            ),
                            criterion.strip()
                        )
                    )

            saved_requirements.append({
                "requirement_id": requirement_id,
                "requirement_key": item["requirement_key"],
                "title": item["title"],
                "acceptance_criteria_count": len(
                    item["acceptance_criteria"]
                )
            })

        return {
            "project_id": project_id,
            "document_id": document_id,
            "requirements_saved": len(saved_requirements),
            "extraction_method": extraction_result["extraction_method"],
            "warnings": extraction_result["warnings"],
            "requirements": saved_requirements,
            "message": "Requirements and acceptance criteria saved successfully"
        }


@router.get("/")
def get_project_requirements(
    project_id: int,
    authorized_user: dict = Depends(
        require_project_permission(Permissions.REQUIREMENT_VIEW)
    ),
):

    with get_connection() as conn:

        project = conn.execute(
            "SELECT id FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found"
            )

        rows = conn.execute(
            """
            SELECT
                r.id,
                r.project_id,
                r.document_id,
                r.requirement_key,
                r.title,
                r.description,
                r.priority,
                r.review_status,
                r.created_at,
                d.file_name
            FROM extracted_requirements r
            LEFT JOIN requirement_documents d
                ON r.document_id = d.id
            WHERE r.project_id = ?
            ORDER BY r.id DESC
            """,
            (project_id,)
        ).fetchall()

        requirements = []

        for row in rows:

            requirement = dict(row)

            criteria = conn.execute(
                """
                SELECT id, criterion_key, description
                FROM acceptance_criteria
                WHERE requirement_id = ?
                ORDER BY id
                """,
                (requirement["id"],)
            ).fetchall()

            requirement["acceptance_criteria"] = [
                dict(item) for item in criteria
            ]

            requirements.append(requirement)

        return {
            "project_id": project_id,
            "total_requirements": len(requirements),
            "requirements": requirements
        }
