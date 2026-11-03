
import re
from typing import Any


SCENARIO_TYPES = [
    "positive",
    "negative",
    "boundary",
    "api",
    "integration",
]


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _extract_statements(text: str) -> list[str]:
    """Extract individual requirement and acceptance-criteria statements."""

    statements = []

    for line in text.splitlines():
        line = line.strip()

        line = re.sub(
            r"^(?:[-*•]|\d+[.)])\s*",
            "",
            line
        )

        parts = re.split(
            r"(?<=[.!?])\s+(?=[A-Z])",
            line
        )

        for part in parts:
            part = _clean_text(part)

            if len(part) >= 8:
                statements.append(part)

    if not statements and text.strip():
        statements.append(_clean_text(text))

    return statements


def _make_test_case(
    number: int,
    requirement: str,
    scenario_type: str,
    title: str,
    preconditions: str,
    steps: list[str],
    test_data: str,
    expected_result: str,
    priority: str = "medium",
) -> dict[str, Any]:

    return {
        "test_case_id": f"TC-GEN-{number:03d}",
        "requirement_reference": requirement[:200],
        "title": title,
        "description": requirement,
        "scenario_type": scenario_type,
        "priority": priority,
        "preconditions": preconditions,
        "test_steps": steps,
        "test_data": test_data,
        "expected_result": expected_result,
        "status": "not_executed",
        "generation_method": "rule_based",
    }



def _generate_for_statement(
    statement: str,
    start_number: int,
) -> list[dict[str, Any]]:

    statement = _clean_text(statement)
    lower = statement.lower()

    cases = []

    def add_case(
        scenario_type: str,
        title: str,
        preconditions: str,
        steps: list[str],
        test_data: str,
        expected_result: str,
        priority: str = "medium",
    ) -> None:

        cases.append(
            _make_test_case(
                start_number + len(cases),
                statement,
                scenario_type,
                title,
                preconditions,
                steps,
                test_data,
                expected_result,
                priority,
            )
        )

    # Requirement classification.
    negative_indicators = [
        "should be rejected",
        "must be rejected",
        "should not allow",
        "must not allow",
        "should prevent",
        "must prevent",
        "not permitted",
        "not allowed",
        "invalid credentials",
        "unauthorized access",
        "access denied",
    ]

    is_negative_statement = any(
        phrase in lower for phrase in negative_indicators
    )

    is_mandatory = any(
        phrase in lower
        for phrase in (
            "required",
            "mandatory",
            "must provide",
            "cannot be empty",
            "must not be empty",
        )
    )

        # Identify password reset separately from login.
    is_password_reset = bool(
            re.search(
                r"\b(?:reset|recover|forgot|forget)\b.{0,40}\bpassword\b"
                r"|\bpassword\b.{0,40}\b(?:reset|recovery)\b",
                lower,
            )
        )

    # Password alone must not classify a requirement as login.
    has_authentication = (
        not is_password_reset
        and any(
            word in lower
            for word in (
                "login",
                "sign in",
                "authentication",
                "credentials",
            )
        )
    )

        # Positive scenario.
    if not is_negative_statement and not is_mandatory:

        if is_password_reset:
            steps = [
                "Open the password reset feature.",
                "Enter a registered email address.",
                "Submit the password reset request.",
                "Verify that the password reset request is accepted.",
            ]

            expected = (
                "The system should accept the registered email address "
                "and allow the user to reset the password."
            )

            test_data = "Registered email address."

        elif has_authentication:
            steps = [
                "Open the login page.",
                "Enter a registered username.",
                "Enter the correct password.",
                "Click the Login button.",
                "Verify the login result.",
            ]

            expected = (
                "The user should be authenticated successfully "
                "and redirected to the appropriate page."
            )

            test_data = "Registered username and correct password."

        else:
            steps = [
                "Open the relevant application feature.",
                "Enter valid data according to the requirement.",
                "Submit the request.",
                "Verify the application response.",
            ]

            expected = (
                "The application should process the request "
                "successfully and display the expected result."
            )

            test_data = "Valid input satisfying the requirement."

        add_case(
            "positive",
            (
                "Verify password reset using a registered email address"
                if is_password_reset
                else f"Verify successful behavior: {statement[:100]}"
            ),
            (
                "A registered email address is available."
                if is_password_reset
                else "The application is available and the user has the required access."
            ),
            steps,
            test_data,
            expected,
            "high",
        )

    # Mandatory-field validation.
    if is_mandatory:

        if has_authentication:
            steps = [
                "Open the login page.",
                "Enter a registered username.",
                "Leave the password field empty.",
                "Click the Login button.",
                "Verify the password validation message.",
            ]

            test_data = (
                "Registered username and empty password."
            )

            expected = (
                "Login should be blocked and a clear password-required "
                "validation message should be displayed."
            )

        else:
            steps = [
                "Open the relevant form.",
                "Leave the mandatory field empty.",
                "Fill in other required fields with valid values.",
                "Submit the form.",
                "Verify the mandatory-field validation message.",
            ]

            test_data = "Empty mandatory field with other valid form data."

            expected = (
                "Submission should be prevented and a clear validation "
                "message should identify the missing mandatory field."
            )

        add_case(
            "negative",
            "Verify mandatory field validation",
            "The relevant form is available.",
            steps,
            test_data,
            expected,
            "high",
        )

    # Authentication negative scenario.
    if has_authentication:

        already_describes_invalid_credentials = any(
            phrase in lower
            for phrase in (
                "invalid credentials",
                "incorrect password",
                "wrong password",
            )
        )

        if already_describes_invalid_credentials:
            title = "Verify rejection of invalid credentials"
        else:
            title = "Verify login with incorrect credentials"

        add_case(
            "negative",
            title,
            "A registered user account exists.",
            [
                "Open the login page.",
                "Enter a registered username.",
                "Enter an incorrect password.",
                "Click the Login button.",
                "Verify that access is denied.",
            ],
            "Registered username and incorrect password.",
            (
                "Login should be rejected. An appropriate error message "
                "should be displayed, and the user should not gain access."
            ),
            "high",
        )

    # Generic negative scenario for non-authentication requirements.
    elif (
            not is_mandatory
            and not is_negative_statement
            and not is_password_reset
        ):

        add_case(
            "negative",
            f"Verify invalid input handling: {statement[:85]}",
            "The application is available.",
            [
                "Open the relevant application feature.",
                "Enter invalid or incomplete input.",
                "Submit the request.",
                "Verify the validation response.",
            ],
            "Invalid or incomplete input.",
            (
                "The application should reject invalid input, display "
                "an appropriate validation message, and avoid unintended changes."
            ),
            "high",
        )

    # Boundary scenario.
    boundary_indicators = [
        "minimum", "maximum", "min ", "max ",
        "at least", "at most", "between",
        "range", "length", "limit", "boundary",
        "character", "numeric value", "age",
        "quantity", "size",
    ]

    if any(word in lower for word in boundary_indicators):
        add_case(
            "boundary",
            f"Verify boundary conditions: {statement[:85]}",
            "The valid input limits or business constraints are known.",
            [
                "Open the relevant application feature.",
                "Identify the minimum and maximum permitted values.",
                "Enter the minimum permitted value.",
                "Enter the maximum permitted value.",
                "Test values immediately outside the permitted limits.",
            ],
            "Minimum, maximum, and immediately out-of-range values.",
            (
                "The application should accept valid boundary values "
                "and reject values outside the defined limits."
            ),
            "medium",
        )

    # API scenario.
    api_indicators = [
        "api", "endpoint", "rest", "http",
        "request", "response", "status code",
        "json payload", "api call",
    ]

    if any(word in lower for word in api_indicators):
        add_case(
            "api",
            f"Verify API behavior: {statement[:90]}",
            "The API endpoint and authentication requirements are available.",
            [
                "Prepare the API request with required headers and payload.",
                "Send the request to the relevant endpoint.",
                "Verify the HTTP status code.",
                "Validate the response body and business data.",
            ],
            "API request payload based on the requirement.",
            (
                "The API should return the expected response, status code, "
                "and correct business data."
            ),
            "high",
        )

    # Integration scenario.
    integration_indicators = [
        "integration", "integrate", "integrated",
        "third-party", "external service",
        "dependent service", "dependent module",
        "database synchronization", "payment gateway",
        "notification service",
    ]

    if any(word in lower for word in integration_indicators):
        add_case(
            "integration",
            f"Verify integrated behavior: {statement[:85]}",
            "All dependent services or modules are available.",
            [
                "Initiate the action described in the requirement.",
                "Verify communication with the dependent component.",
                "Verify the data transferred between components.",
                "Verify the final result in the dependent system.",
            ],
            "Valid input that exercises the integration flow.",
            (
                "The integrated components should exchange correct data "
                "and complete the expected business flow."
            ),
            "medium",
        )

    return cases


def generate_test_cases(
    requirement_text: str,
    acceptance_criteria: str = "",
    scenario_types: list[str] | None = None,
    max_test_cases: int = 50,
) -> dict[str, Any]:
    """
    Generate structured test cases from requirement text.

    This implementation is rule-based.
    It does not call an external AI model.
    """

    raw_requirement = str(requirement_text or "").strip()
    raw_acceptance = str(acceptance_criteria or "").strip()

    requirement_text = _clean_text(raw_requirement)
    acceptance_criteria = _clean_text(raw_acceptance)

    if not requirement_text and not acceptance_criteria:
        raise ValueError(
            "Requirement text or acceptance criteria is required."
        )

    if (
        not isinstance(max_test_cases, int)
        or isinstance(max_test_cases, bool)
        or not 1 <= max_test_cases <= 200
    ):
        raise ValueError(
            "max_test_cases must be between 1 and 200."
        )

    if scenario_types is None:
        selected_types = SCENARIO_TYPES.copy()
    else:
        selected_types = list(dict.fromkeys(
            item.strip().lower()
            for item in scenario_types
            if isinstance(item, str)
        ))

        invalid_types = [
            item for item in selected_types
            if item not in SCENARIO_TYPES
        ]

        if invalid_types:
            raise ValueError(
                f"Unsupported scenario types: {invalid_types}"
            )

        if not selected_types:
            raise ValueError(
                "At least one valid scenario type must be selected."
            )

    # Preserve line breaks during statement extraction.
    combined_text = "\n".join(
        part for part in (
            raw_requirement,
            raw_acceptance,
        ) if part
    )

    statements = _extract_statements(combined_text)

    generated = []

    for statement in statements:
        next_number = len(generated) + 1

        generated.extend(
            _generate_for_statement(
                statement,
                next_number,
            )
        )

    # Filter selected scenario types and enforce the requested limit.
    filtered_cases = [
        case for case in generated
        if case["scenario_type"] in selected_types
    ][:max_test_cases]

    # Remove duplicate cases based on scenario type and title.
    unique_cases = []
    seen_cases = set()

    for case in filtered_cases:
        duplicate_key = (
            case["scenario_type"],
            case["title"].strip().lower(),
        )

        if duplicate_key not in seen_cases:
            seen_cases.add(duplicate_key)
            unique_cases.append(case)

    # Reassign sequential IDs after filtering and duplicate removal.
    for index, case in enumerate(unique_cases, start=1):
        case["test_case_id"] = f"TC-GEN-{index:03d}"

    summary = {
        scenario_type: sum(
            1 for case in unique_cases
            if case["scenario_type"] == scenario_type
        )
        for scenario_type in SCENARIO_TYPES
    }

    return {
        "success": True,
        "generation_method": "rule_based",
        "message": (
            "Test cases generated successfully. "
            "Review generated cases against the original requirement."
        ),
        "input": {
            "requirement_text": requirement_text,
            "acceptance_criteria": acceptance_criteria,
        },
        "summary": {
            "total_test_cases": len(unique_cases),
            "scenario_type_distribution": summary,
        },
        "test_cases": unique_cases,
    }
