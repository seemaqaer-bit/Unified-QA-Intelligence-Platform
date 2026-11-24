
import hashlib
import hmac
import secrets


SESSION_TOKEN_BYTES = 32
CSRF_TOKEN_BYTES = 32


def generate_session_token() -> str:
    """Generate a cryptographically secure opaque session token."""
    return secrets.token_urlsafe(SESSION_TOKEN_BYTES)


def hash_session_token(token: str) -> str:
    """Return a SHA-256 digest of a session token."""
    if not isinstance(token, str) or not token:
        raise ValueError("Invalid session token.")

    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    """Generate an independent cryptographically secure CSRF token."""
    return secrets.token_urlsafe(CSRF_TOKEN_BYTES)


def hash_csrf_token(token: str) -> str:
    """Return a SHA-256 digest of a CSRF token."""
    if not isinstance(token, str) or not token:
        raise ValueError("Invalid CSRF token.")

    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_csrf_token(token: str, stored_hash: str) -> bool:
    """Compare a submitted CSRF token against its stored digest."""
    if not isinstance(token, str) or not token:
        return False

    if not isinstance(stored_hash, str) or not stored_hash:
        return False

    submitted_hash = hash_csrf_token(token)

    return hmac.compare_digest(submitted_hash, stored_hash)

