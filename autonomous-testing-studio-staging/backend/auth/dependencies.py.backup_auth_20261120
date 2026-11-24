
from fastapi import Depends, HTTPException, Request, status

from backend.auth.config import AUTH_SETTINGS
from backend.auth.permissions import has_permission
from backend.auth.session_service import (
    get_active_session,
    validate_csrf_token,
)
from backend.database import get_connection


def get_current_user(request: Request) -> dict:
    """
    Authenticate the request using the server-side session cookie.
    """

    session_token = request.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )

    if not session_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    user = get_active_session(session_token)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session.",
        )

    return user


def require_csrf(
    request: Request,
    current_user: dict = Depends(get_current_user),
) -> dict:
    """
    Require a valid CSRF token for state-changing requests.

    Attach this dependency explicitly to POST, PUT, PATCH and
    DELETE endpoints. GET endpoints should remain read-only.
    """

    session_token = request.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )

    csrf_token = request.headers.get(
        AUTH_SETTINGS.csrf_header_name
    )

    if not session_token or not csrf_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed.",
        )

    if not validate_csrf_token(session_token, csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed.",
        )

    return current_user


def require_platform_admin(
    current_user: dict = Depends(get_current_user),
) -> dict:
    """
    Require a global platform administrator.
    """

    if current_user.get("is_platform_admin") is not True:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator access required.",
        )

    return current_user


def require_project_permission(permission: str):
    """
    Create a dependency that checks:
    1. Authenticated user.
    2. Project existence.
    3. Active project membership.
    4. Required permission.

    Platform Admin has global access but does not receive an
    artificial project membership.
    """

    def dependency(
        request: Request,
        current_user: dict = Depends(get_current_user),
    ) -> dict:

        raw_project_id = request.path_params.get("project_id")

        try:
            project_id = int(raw_project_id)
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid project ID.",
            )

        if project_id <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid project ID.",
            )

        is_admin = (
            current_user.get("is_platform_admin") is True
        )

        with get_connection() as conn:

            project = conn.execute(
                "SELECT id FROM projects WHERE id = ?",
                (project_id,),
            ).fetchone()

            if project is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Project not found.",
                )

            project_role = None

            if not is_admin:

                membership = conn.execute(
                    """
                    SELECT role
                    FROM project_memberships
                    WHERE project_id = ?
                      AND user_id = ?
                      AND status = 'active'
                    """,
                    (
                        project_id,
                        current_user["user_id"],
                    ),
                ).fetchone()

                if membership is None:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Active project membership required.",
                    )

                project_role = membership["role"]

        if not has_permission(
            permission=permission,
            project_role=project_role,
            is_platform_admin=is_admin,
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient project permissions.",
            )

        result = dict(current_user)
        result["project_id"] = project_id
        result["project_role"] = project_role

        return result

    return dependency
