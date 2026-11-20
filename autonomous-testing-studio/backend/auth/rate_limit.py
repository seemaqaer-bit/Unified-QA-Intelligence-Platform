
import hashlib
import hmac

from backend.auth.config import AUTH_SETTINGS


def _get_secret() -> bytes:
    secret = AUTH_SETTINGS.login_rate_limit_secret

    if not isinstance(secret, str) or len(secret) < 32:
        raise RuntimeError(
            "Login rate-limit secret is not configured securely."
        )

    return secret.encode("utf-8")


def _create_key(value: str, purpose: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("Rate-limit identity is invalid.")

    if purpose not in ("account", "ip"):
        raise ValueError("Unsupported rate-limit identity type.")

    normalized = value.strip().lower()

    if not normalized:
        raise ValueError("Rate-limit identity is invalid.")

    message = f"ats-login-rate-limit:{purpose}:{normalized}".encode(
        "utf-8"
    )

    return hmac.new(
        _get_secret(),
        message,
        hashlib.sha256,
    ).hexdigest()


def create_account_key(email: str) -> str:
    return _create_key(email, "account")


def create_ip_key(ip_address: str) -> str:
    return _create_key(ip_address, "ip")
