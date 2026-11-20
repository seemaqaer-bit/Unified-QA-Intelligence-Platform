
import getpass
import re
import sqlite3
import sys

from argon2.exceptions import HashingError

from backend.auth.password import hash_password
from backend.database import get_connection
from backend.startup import initialize_application_database


MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024


def validate_email(email: str) -> str:
    email = email.strip().lower()

    if len(email) > 254 or not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        email,
    ):
        raise ValueError("Please enter a valid email address.")

    return email


def create_initial_admin(
    email: str,
    display_name: str,
    password: str,
) -> int:
    """
    Create the first platform administrator.

    The platform-admin existence check and account insertion happen
    in one immediate database transaction.
    """
    email = validate_email(email)

    if not isinstance(password, str):
        raise ValueError("Invalid password.")

    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must contain {MIN_PASSWORD_LENGTH} to "
            f"{MAX_PASSWORD_LENGTH} characters."
        )

    display_name = display_name.strip() or None

    # Perform expensive password hashing before acquiring the DB lock.
    password_hash = hash_password(password)

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        existing_admin = conn.execute(
            """
            SELECT id
            FROM users
            WHERE is_platform_admin = 1
            LIMIT 1
            """
        ).fetchone()

        if existing_admin:
            raise RuntimeError(
                "A platform administrator already exists."
            )

        cursor = conn.execute(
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
            (email, password_hash, display_name),
        )

        user_id = cursor.lastrowid

        conn.execute(
            """
            INSERT INTO security_audit_events (
                actor_user_id,
                event_type,
                target_type,
                target_id,
                metadata_json
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                user_id,
                "platform_admin_bootstrapped",
                "user",
                str(user_id),
                '{"method":"one_time_cli"}',
            ),
        )

        conn.commit()
        return user_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def main():
    try:
        # Ensure all database migrations have been applied.
        initialize_application_database()

        email = input("Initial Admin email: ")
        display_name = input("Display name (optional): ")

        password = getpass.getpass("Initial Admin password: ")
        confirmation = getpass.getpass("Confirm password: ")

        if password != confirmation:
            raise ValueError("Passwords do not match.")

        user_id = create_initial_admin(
            email=email,
            display_name=display_name,
            password=password,
        )

        print("\nInitial platform administrator created successfully.")
        print(f"Admin user ID: {user_id}")

    except KeyboardInterrupt:
        print("\nBootstrap cancelled.")
        sys.exit(1)

    except (ValueError, RuntimeError, sqlite3.IntegrityError):
        print("\nAdmin bootstrap rejected. Check the input and database state.")
        sys.exit(1)

    except HashingError:
        print("\nPassword hashing failed. No administrator was created.")
        sys.exit(1)

    except Exception:
        print(
            "\nAdmin bootstrap could not be completed. "
            "Check the database state before retrying."
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
