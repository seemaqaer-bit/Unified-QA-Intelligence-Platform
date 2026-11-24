import pytest

from backend.generators.test_case_generator import generate_test_cases


REQUIREMENT = {
    "id": 1,
    "requirement_key": "REQ-IDENTITY-001",
    "review_status": "approved",
}


def make_criterion(criterion_id, criterion_key, description):
    return {
        "id": criterion_id,
        "criterion_key": criterion_key,
        "description": description,
    }


def test_generated_scenario_codes_are_unique_for_email_criterion():
    criterion = make_criterion(
        101,
        "REQ-IDENTITY-001-AC-001",
        "User email address is used for login.",
    )

    generated = generate_test_cases(REQUIREMENT, [criterion])

    codes = [case["scenario_code"] for case in generated]

    assert len(codes) == len(set(codes))
    assert all(case["criterion_id"] == 101 for case in generated)
    assert {
        "email.registered.valid_login",
        "email.unregistered.rejected",
        "email.format.validation",
    }.issubset(set(codes))


def test_same_criterion_id_and_scenario_code_are_deduplicated():
    criterion = make_criterion(
        102,
        "REQ-IDENTITY-001-AC-002",
        "User email address is used for login.",
    )

    generated = generate_test_cases(
        REQUIREMENT,
        [criterion, criterion.copy()],
    )

    identities = [
        (case["criterion_id"], case["scenario_code"])
        for case in generated
    ]

    assert len(identities) == len(set(identities))
    assert len(generated) == 3


def test_different_criterion_ids_are_not_merged_when_keys_match():
    first = make_criterion(
        103,
        "DUPLICATE-KEY",
        "User email address is used for login.",
    )
    second = make_criterion(
        104,
        "DUPLICATE-KEY",
        "User email address is used for login.",
    )

    generated = generate_test_cases(REQUIREMENT, [first, second])

    assert len(generated) == 6
    assert {case["criterion_id"] for case in generated} == {103, 104}


def test_missing_id_and_blank_criterion_key_are_rejected():
    criterion = make_criterion(
        None,
        "   ",
        "User email address is used for login.",
    )

    with pytest.raises(
        ValueError,
        match="must have an id or a non-empty criterion_key",
    ):
        generate_test_cases(REQUIREMENT, [criterion])


def test_criterion_key_is_used_when_database_id_is_missing():
    criterion = make_criterion(
        None,
        "REQ-IDENTITY-001-AC-FALLBACK",
        "User email address is used for login.",
    )

    generated = generate_test_cases(REQUIREMENT, [criterion])

    assert len(generated) == 3
    assert all(case["criterion_id"] is None for case in generated)
    assert all(
        case["criterion_key"] == "REQ-IDENTITY-001-AC-FALLBACK"
        for case in generated
    )
