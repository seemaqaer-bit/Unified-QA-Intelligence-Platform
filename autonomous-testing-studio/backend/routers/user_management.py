
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from backend.auth.config import AUTH_SETTINGS
from backend.auth.dependencies import require_csrf
from backend.services.invitation_service import (
    InvitationDeliveryUnavailable,
    InvitationRejected,
    accept_invitation,
    create_invitation,
)


router = APIRouter(
    prefix="/api/users",
    tags=["User Management"],
)


class CreateInvitationRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=12, max_length=1024)
    display_name: str | None = Field(
        default=None,
        max_length=150,
    )


@router.post("/invitations", status_code=status.HTTP_201_CREATED)
def create_user_invitation(
    payload: CreateInvitationRequest,
    current_user: dict = Depends(require_csrf),
):
    """
    Create a global invitation.

    Only an authenticated Platform Admin with a valid CSRF token
    may create an invitation.
    """

    if current_user.get("is_platform_admin") is not True:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator access required.",
        )

    try:
        invitation = create_invitation(
            admin_user_id=current_user["user_id"],
            email=payload.email,
        )

        # The token is placed in the URL fragment, not the query string.
        # It is therefore not sent automatically in the HTTP request.
        invitation_link = (
            AUTH_SETTINGS.frontend_base_url.rstrip("/")
            + "/#/accept-invitation?token="
            + quote(invitation["token"], safe="")
        )

        return {
            "message": "Invitation created successfully.",
            "invitation": {
                "id": invitation["invitation_id"],
                "email": invitation["email"],
                "invitation_link": invitation_link,
                "expires_at": invitation["expires_at"],
            },
        }

    except InvitationDeliveryUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Invitation creation is currently unavailable.",
        )

    except InvitationRejected:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invitation could not be created.",
        )

    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid invitation details.",
        )

    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Invitation service temporarily unavailable.",
        )


@router.post("/invitations/accept")
def accept_user_invitation(
    payload: AcceptInvitationRequest,
):
    """
    Public endpoint for accepting a one-time invitation.

    Successful acceptance creates an account but does not grant
    project membership or automatically create a login session.
    """

    try:
        result = accept_invitation(
            token=payload.token,
            password=payload.password,
            display_name=payload.display_name,
        )

        return {
            "message": "Account activated successfully. Please log in.",
            "user": {
                "id": result["user_id"],
                "email": result["email"],
                "display_name": result["display_name"],
            },
        }

    except InvitationRejected:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation is invalid, expired or already used.",
        )

    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid account details.",
        )

    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Account activation is temporarily unavailable.",
        )
