
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

import backend.database as database
from backend.migrate_login_rate_limits import migrate
from backend.auth.rate_limit_service import (
    is_login_rate_limited,
    record_failed_login,
    clear_account_failures,
    cleanup_expired_attempts,
)
from concurrent.futures import ThreadPoolExecutor

from backend.auth.rate_limit_service import (
    reserve_login_attempt,
    finalize_login_attempt,
)


@pytest.fixture
def isolated_rate_limit_db(monkeypatch, tmp_path):
    test_db = tmp_path / "rate_limit_test.db"

    monkeypatch.setattr(database, "DB_PATH", test_db)

    migrate()

    return test_db


def make_key(number):
    return format(number, "064x")


def test_account_limit_after_five_failures(isolated_rate_limit_db):
    account = make_key(1)
    ip = make_key(100)

    assert is_login_rate_limited(account, ip) is False

    for _ in range(5):
        record_failed_login(account, ip)

    assert is_login_rate_limited(account, ip) is True


def test_ip_limit_after_twenty_failures(isolated_rate_limit_db):
    ip = make_key(200)

    for number in range(1, 21):
        account = make_key(number)
        record_failed_login(account, ip)

    assert is_login_rate_limited(
        make_key(999),
        ip,
    ) is True


def test_success_clears_account_failures(isolated_rate_limit_db):
    account = make_key(2)
    ip = make_key(300)

    for _ in range(5):
        record_failed_login(account, ip)

    assert is_login_rate_limited(account, ip) is True

    deleted = clear_account_failures(account)

    assert deleted == 5
    assert is_login_rate_limited(account, ip) is False


def test_expired_attempts_are_removed(isolated_rate_limit_db):
    old_timestamp = (
        datetime.now(timezone.utc) - timedelta(minutes=20)
    ).isoformat()

    with sqlite3.connect(isolated_rate_limit_db) as conn:
        conn.execute(
            """
            INSERT INTO login_rate_limit_attempts (
                account_key,
                ip_key,
                attempted_at
            )
            VALUES (?, ?, ?)
            """,
            (
                make_key(3),
                make_key(400),
                old_timestamp,
            ),
        )

    deleted = cleanup_expired_attempts()

    assert deleted == 1

    with sqlite3.connect(isolated_rate_limit_db) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM login_rate_limit_attempts"
        ).fetchone()[0]

    assert count == 0

def test_concurrent_account_reservations_respect_limit(
    isolated_rate_limit_db,
):
    account = make_key(500)
    ip = make_key(600)

    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(
            executor.map(
                lambda _: reserve_login_attempt(account, ip),
                range(10),
            )
        )

    accepted = [reservation for reservation in results if reservation]

    assert len(accepted) == 5

    for reservation_id in accepted:
        assert finalize_login_attempt(
            reservation_id,
            success=False,
        ) is True

    assert is_login_rate_limited(account, ip) is True


def test_concurrent_ip_reservations_respect_limit(
    isolated_rate_limit_db,
):
    ip = make_key(700)

    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(
            executor.map(
                lambda number: reserve_login_attempt(
                    make_key(800 + number),
                    ip,
                ),
                range(25),
            )
        )

    accepted = [reservation for reservation in results if reservation]

    assert len(accepted) == 20
