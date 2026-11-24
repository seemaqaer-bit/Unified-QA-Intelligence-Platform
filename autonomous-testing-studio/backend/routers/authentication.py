
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from backend.auth.dependencies import (
    get_current_user,
    require_csrf,
)
from pydantic import BaseModel, Field

from backend.auth.config import AUTH_SETTINGS
from backend.auth.password import hash_password, verify_password
from backend.auth.rate_limit import (
    create_account_key,
    create_ip_key,
)
from backend.auth.rate_limit_service import (
    reserve_login_attempt,
    finalize_login_attempt,
)
from backend.auth.session_service import (
    create_session,
    revoke_session,
    rotate_csrf_token,
)
from backend.database import get_connection



router = APIRouter(prefix="/api/auth", tags=["Authentication"])

GENERIC_LOGIN_ERROR = "Invalid email or password."

# Random dummy hash to reduce account-enumeration timing differences.
DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(32))


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
):
    email = payload.email.strip().lower()

    if (
        not email
        or email.count("@") != 1
        or any(char.isspace() for char in email)
    ):
        raise HTTPException(
            status_code=401,
            detail=GENERIC_LOGIN_ERROR,
        )

    client = request.client
    ip_address = client.host if client else None

    if not isinstance(ip_address, str) or not ip_address:
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable.",
        )

    try:
        account_key = create_account_key(email)
        ip_key = create_ip_key(ip_address)

        reservation_id = reserve_login_attempt(
            account_key,
            ip_key,
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable.",
        )

    if reservation_id is None:
        raise HTTPException(
            status_code=401,
            detail=GENERIC_LOGIN_ERROR,
        )

    session = None

    try:
        with get_connection() as conn:
            user = conn.execute(
                """
                SELECT
                    id,
                    email,
                    display_name,
                    password_hash,
                    is_active,
                    is_platform_admin
                FROM users
                WHERE email = ?
                """,
                (email,),
            ).fetchone()

        if user is None:
            verify_password(
                DUMMY_PASSWORD_HASH,
                payload.password,
            )
            credentials_valid = False

        else:
            password_valid = verify_password(
                user["password_hash"],
                payload.password,
            )

            credentials_valid = (
                password_valid
                and bool(user["is_active"])
            )

        if not credentials_valid:
            finalize_login_attempt(
                reservation_id,
                success=False,
            )

            raise HTTPException(
                status_code=401,
                detail=GENERIC_LOGIN_ERROR,
            )

        # Create the session before clearing failed attempts.
        session = create_session(
            user_id=user["id"],
            user_agent=request.headers.get("user-agent"),
        )

        finalized = finalize_login_attempt(
            reservation_id,
            success=True,
        )

        if not finalized:
            revoke_session(session["session_token"])

            raise HTTPException(
                status_code=401,
                detail=GENERIC_LOGIN_ERROR,
            )

        with get_connection() as conn:
            conn.execute(
                """
                UPDATE users
                SET last_login_at = CURRENT_TIMESTAMP
                WHERE id = ?
                  AND is_active = 1
                """,
                (user["id"],),
            )

        response.set_cookie(
            key=AUTH_SETTINGS.session_cookie_name,
            value=session["session_token"],
            httponly=True,
            secure=AUTH_SETTINGS.cookie_secure,
            samesite=AUTH_SETTINGS.cookie_samesite,
            path="/",
            max_age=AUTH_SETTINGS.session_absolute_hours * 3600,
        )

        return {
            "message": "Login successful.",
            "user": {
                "id": user["id"],
                "email": user["email"],
                "display_name": user["display_name"],
                "is_platform_admin": bool(
                    user["is_platform_admin"]
                ),
            },
            "csrf_token": session["csrf_token"],
            "expires_at": session["expires_at"],
        }

    except HTTPException:
        raise

    except Exception:
        if session is not None:
            try:
                revoke_session(session["session_token"])
            except Exception:
                pass

        # Do not expose internal authentication or database errors.
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable.",
        )

@router.post("/csrf")
def recover_csrf_token(request: Request, response: Response):
    """
    Recover and rotate the CSRF token for an active session.
    Requires an exact match with the configured frontend Origin.
    """
    origin = request.headers.get("origin")

    if origin != AUTH_SETTINGS.frontend_base_url:
        raise HTTPException(
            status_code=403,
            detail="CSRF recovery request rejected.",
        )

    session_token = request.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )

    if not session_token:
        raise HTTPException(
            status_code=401,
            detail="Authentication required.",
        )

    try:
        csrf_token = rotate_csrf_token(session_token)

        if csrf_token is None:
            raise HTTPException(
                status_code=401,
                detail="Authentication required.",
            )

        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"

        return {
            "csrf_token": csrf_token,
        }

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable.",
        )

@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    current_user: dict = Depends(require_csrf),
):
    session_token = request.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )

    if not session_token:
        raise HTTPException(
            status_code=401,
            detail="Authentication required.",
        )

    try:
        revoke_session(session_token)

        response.delete_cookie(
            key=AUTH_SETTINGS.session_cookie_name,
            path="/",
            httponly=True,
            secure=AUTH_SETTINGS.cookie_secure,
            samesite=AUTH_SETTINGS.cookie_samesite,
        )

        return {
            "message": "Logout successful."
        }

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable.",
        )
@router.get("/me")
def get_me(
    current_user: dict = Depends(get_current_user),
):
    """
    Return the authenticated user's safe profile information.
    """

    return {
        "user": {
            "id": current_user["user_id"],
            "email": current_user["email"],
            "display_name": current_user["display_name"],
            "is_platform_admin": current_user["is_platform_admin"],
        }
    }