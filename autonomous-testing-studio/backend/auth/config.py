
import os
from dataclasses import dataclass
from urllib.parse import urlsplit


def _read_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw_value = os.environ.get(name, str(default))

    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        raise RuntimeError(f"{name} must be a valid integer.")

    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} is outside the allowed range.")

    return value


def _read_bool(name: str, default: bool) -> bool:
    raw_value = os.environ.get(name)

    if raw_value is None:
        return default

    normalized = raw_value.strip().lower()

    if normalized in ("true", "1", "yes"):
        return True

    if normalized in ("false", "0", "no"):
        return False

    raise RuntimeError(f"{name} must be true or false.")


@dataclass(frozen=True)
class AuthSettings:
    session_idle_minutes: int
    session_absolute_hours: int
    cookie_secure: bool
    cookie_samesite: str
    session_cookie_name: str
    csrf_header_name: str
    login_account_max_attempts: int
    login_ip_max_attempts: int
    login_rate_window_minutes: int
    login_rate_limit_secret: str
    allow_development_invitation_links: bool
    frontend_base_url: str


def load_auth_settings() -> AuthSettings:
    environment = os.environ.get("ATS_ENVIRONMENT", "development").strip().lower()

    if environment not in ("development", "test", "production"):
        raise RuntimeError("ATS_ENVIRONMENT is invalid.")

    cookie_secure = _read_bool(
        "ATS_COOKIE_SECURE",
        environment == "production",
    )

    if environment == "production" and not cookie_secure:
        raise RuntimeError("Secure cookies are mandatory in production.")

    samesite = os.environ.get(
        "ATS_COOKIE_SAMESITE",
        "lax",
    ).strip().lower()

    if samesite not in ("lax", "strict"):
        raise RuntimeError("ATS_COOKIE_SAMESITE must be lax or strict.")

    rate_limit_secret = os.environ.get(
        "ATS_LOGIN_RATE_LIMIT_SECRET", ""
    ).strip()

    if environment == "production" and len(rate_limit_secret) < 32:
        raise RuntimeError(
            "ATS_LOGIN_RATE_LIMIT_SECRET must contain at least 32 characters in production."
        )

    allow_invitation_links = _read_bool(
        "ATS_ALLOW_DEVELOPMENT_INVITATION_LINKS",
        environment == "development",
        )

    if environment == "production" and allow_invitation_links:
        raise RuntimeError(
            "Development invitation links cannot be enabled in production."
        )

    frontend_base_url = os.environ.get(
        "ATS_FRONTEND_BASE_URL",
        "http://127.0.0.1:5173" if environment != "production" else "",
    ).strip().rstrip("/")

    if frontend_base_url:
        parsed_frontend_url = urlsplit(frontend_base_url)

        if (
            parsed_frontend_url.scheme not in ("http", "https")
            or not parsed_frontend_url.hostname
            or parsed_frontend_url.username
            or parsed_frontend_url.password
            or parsed_frontend_url.path
            or parsed_frontend_url.query
            or parsed_frontend_url.fragment
        ):
            raise RuntimeError(
                "ATS_FRONTEND_BASE_URL must be a valid origin without a path, query or fragment."
            )

        if environment == "production" and parsed_frontend_url.scheme != "https":
            raise RuntimeError(
                "HTTPS is required for the production frontend URL."
            )

    if environment == "development" and not frontend_base_url:
        raise RuntimeError(
            "ATS_FRONTEND_BASE_URL is required in development."
        )

    return AuthSettings(
        session_idle_minutes=_read_int(
            "ATS_SESSION_IDLE_MINUTES", 30, 5, 1440
        ),
        session_absolute_hours=_read_int(
            "ATS_SESSION_ABSOLUTE_HOURS", 12, 1, 168
        ),
        cookie_secure=cookie_secure,
        cookie_samesite=samesite,
        session_cookie_name="ats_session",
        csrf_header_name="X-CSRF-Token",
        login_account_max_attempts=_read_int(
            "ATS_LOGIN_ACCOUNT_MAX_ATTEMPTS", 5, 1, 100
        ),
        login_ip_max_attempts=_read_int(
            "ATS_LOGIN_IP_MAX_ATTEMPTS", 20, 1, 500
        ),
        login_rate_window_minutes=_read_int(
            "ATS_LOGIN_RATE_WINDOW_MINUTES", 15, 1, 1440
        ),
        login_rate_limit_secret=rate_limit_secret,
        allow_development_invitation_links=allow_invitation_links,
        frontend_base_url=frontend_base_url,
        
    )



AUTH_SETTINGS = load_auth_settings()

