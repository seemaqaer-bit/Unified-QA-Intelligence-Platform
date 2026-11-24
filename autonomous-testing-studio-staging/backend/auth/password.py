
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError


# Explicit Argon2id parameters.
# These can be increased later after performance testing.
PASSWORD_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
)

MAX_PASSWORD_LENGTH = 1024


def hash_password(password: str) -> str:
    """
    Hash a password using Argon2id.

    Passwords are not trimmed or normalized because whitespace
    may be an intentional part of a password.
    """
    if not isinstance(password, str):
        raise TypeError("Password must be a string.")

    if not password:
        raise ValueError("Password cannot be empty.")

    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError("Password exceeds the maximum supported length.")

    return PASSWORD_HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """
    Verify a password safely.

    Invalid hashes and password mismatches return False.
    """
    if not isinstance(password_hash, str) or not password_hash:
        return False

    if not isinstance(password, str) or not password:
        return False

    if len(password) > MAX_PASSWORD_LENGTH:
        return False

    try:
        return PASSWORD_HASHER.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """
    Check whether a stored password hash needs updated parameters.
    """
    if not isinstance(password_hash, str) or not password_hash:
        return True

    try:
        return PASSWORD_HASHER.check_needs_rehash(password_hash)
    except (VerificationError, InvalidHashError):
        return True
