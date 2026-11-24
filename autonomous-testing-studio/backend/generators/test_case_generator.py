
import re


def _normalize_text(value: str) -> str:
    """Normalize text for consistent scenario generation."""
    return re.sub(r"\s+", " ", (value or "").strip())


def _build_test_case(
    requirement_key: str,
    criterion_key: str,
    criterion_id: int | None,
    scenario_code: str,
    criterion: str,
    test_type: str,
    title: str,
    preconditions: str,
    steps: list[str],
    test_data: str,
    expected_result: str,
    priority: str = "medium"
) -> dict:
    return {
        "requirement_key": requirement_key,
        "criterion_key": criterion_key,
        "criterion_id": criterion_id,
        "scenario_code": scenario_code,
        "title": title,
        "test_type": test_type,
        "priority": priority,
        "preconditions": preconditions,
        "test_steps": steps,
        "test_data": test_data,
        "expected_result": expected_result
    }


def _generate_scenarios(
    requirement_key: str,
    criterion_key: str,
    criterion: str,
    criterion_id: int | None = None
) -> list[dict]:

    text = _normalize_text(criterion)
    lower_text = text.lower()

    scenarios = []

    common_precondition = (
        "Application is available in the authorized test environment "
        "and the relevant page is accessible."
    )

    is_negative_criterion = bool(
        re.search(
            r"\b(invalid|incorrect|unauthorized|unregistered|"
            r"error|reject|denied|failure)\b",
            lower_text
        )
    )

    # --------------------------------------------------
    # EMAIL ACCEPTANCE CRITERIA
    # --------------------------------------------------

    if re.search(r"\b(email|e-mail)\b", lower_text):

        if not is_negative_criterion:
            scenarios.append(
                _build_test_case(
                    requirement_key,
                    criterion_key,
                    criterion_id,
                    "email.registered.valid_login",
                    text,
                    "positive",
                    "Verify login with a registered email address",
                    common_precondition,
                    [
                        "Navigate to the application login page.",
                        "Enter a registered email address.",
                        "Enter the corresponding valid password.",
                        "Click the Login button.",
                        "Verify the login response."
                    ],
                    "Registered email: qa.user@example.com",
                    "The application should accept the registered email "
                    "address and process the login request.",
                    "high"
                )
            )

        scenarios.append(
            _build_test_case(
                requirement_key,
                criterion_key,
                criterion_id,
                'email.unregistered.rejected',
                text,
                "negative",
                "Verify login with an unregistered email address",
                common_precondition,
                [
                    "Navigate to the application login page.",
                    "Enter a validly formatted but unregistered email address.",
                    "Enter an invalid password.",
                    "Click the Login button.",
                    "Verify that authentication is not successful."
                ],
                "Email: unknown.user@example.com",
                "The application should not authenticate an unregistered "
                "email address.",
                "high"
            )
        )

        scenarios.append(
            _build_test_case(
                requirement_key,
                criterion_key,
                criterion_id,
                'email.format.validation',
                text,
                "validation",
                "Verify email format validation",
                common_precondition,
                [
                    "Navigate to the application login page.",
                    "Enter an incorrectly formatted email address.",
                    "Enter a password.",
                    "Submit the login form.",
                    "Verify the email validation response."
                ],
                "Email: invalid-email-format",
                "The application should reject the incorrectly formatted "
                "email address and provide appropriate feedback.",
                "medium"
            )
        )

    # --------------------------------------------------
    # PASSWORD ACCEPTANCE CRITERIA
    # --------------------------------------------------

    elif re.search(r"\b(password|credential)\b", lower_text):

        if not is_negative_criterion:
            scenarios.append(
                _build_test_case(
                    requirement_key,
                    criterion_key,
                    criterion_id,
                    'password.valid.authentication',
                    text,
                    "positive",
                    "Verify authentication with a valid password",
                    common_precondition,
                    [
                        "Navigate to the application login page.",
                        "Enter a registered email address.",
                        "Enter the corresponding valid password.",
                        "Click the Login button.",
                        "Verify the authentication response."
                    ],
                    "Password: Valid test-account password",
                    "The application should accept the valid password "
                    "for the registered account.",
                    "high"
                )
            )

        scenarios.append(
            _build_test_case(
                requirement_key,
                criterion_key,
                criterion_id,
                'password.incorrect.rejected',
                text,
                "negative",
                "Verify authentication with an incorrect password",
                common_precondition,
                [
                    "Navigate to the application login page.",
                    "Enter a registered email address.",
                    "Enter an incorrect password.",
                    "Click the Login button.",
                    "Verify that authentication is rejected."
                ],
                "Password: Incorrect test password",
                "The application should reject the incorrect password "
                "and prevent unauthorized login.",
                "high"
            )
        )

        scenarios.append(
            _build_test_case(
                requirement_key,
                criterion_key,
                criterion_id,
                'password.required.validation',
                text,
                "validation",
                "Verify password required-field validation",
                common_precondition,
                [
                    "Navigate to the application login page.",
                    "Enter a registered email address.",
                    "Leave the password field empty.",
                    "Click the Login button.",
                    "Verify the password validation response."
                ],
                "Password: Empty value",
                "The application should prevent submission when the "
                "required password field is empty.",
                "medium"
            )
        )

    # --------------------------------------------------
    # LOGIN / REDIRECTION ACCEPTANCE CRITERIA
    # --------------------------------------------------

    elif re.search(
        r"\b(login|log in|sign in|redirect|dashboard)\b",
        lower_text
    ):

        scenarios.append(
            _build_test_case(
                requirement_key,
                criterion_key,
                criterion_id,
                'login.dashboard.redirect',
                text,
                "positive",
                "Verify successful login and dashboard redirection",
                common_precondition,
                [
                    "Navigate to the application login page.",
                    "Enter registered test-account credentials.",
                    "Click the Login button.",
                    "Wait for the authentication process to complete.",
                    "Verify that the customer dashboard is displayed.",
                    "Verify the resulting page URL and page heading."
                ],
                "Registered test-account email and valid password",
                "The user should successfully log in and be redirected "
                "to the customer dashboard.",
                "high"
            )
        )

    # --------------------------------------------------
    # INVALID CREDENTIAL / ERROR ACCEPTANCE CRITERIA
    # --------------------------------------------------

    elif re.search(
        r"\b(invalid|incorrect|unauthorized|unregistered|error|"
        r"reject|denied|failure)\b",
        lower_text
    ):

        scenarios.append(
            _build_test_case(
                requirement_key,
                criterion_key,
                criterion_id,
                'credentials.invalid.error',
                text,
                "negative",
                "Verify error handling for invalid credentials",
                common_precondition,
                [
                    "Navigate to the application login page.",
                    "Enter invalid test-account credentials.",
                    "Click the Login button.",
                    "Wait for the authentication response.",
                    "Verify that an appropriate error message is displayed.",
                    "Verify that the user remains unauthenticated."
                ],
                "Invalid email and incorrect password",
                "The application should reject invalid credentials, "
                "display an appropriate error message and prevent login.",
                "high"
            )
        )

    # --------------------------------------------------
    # GENERIC POSITIVE ACCEPTANCE CRITERIA
    # --------------------------------------------------

    else:
        scenarios.append(
            _build_test_case(
                requirement_key,
                criterion_key,
                criterion_id,
                'generic.criterion.positive',
                text,
                "positive",
                f"Verify acceptance criterion: {text}",
                common_precondition,
                [
                    "Navigate to the relevant application page.",
                    "Prepare the required valid test data.",
                    "Perform the action described in the acceptance criterion.",
                    "Observe the application response.",
                    "Verify the expected application behavior."
                ],
                "Valid test data as specified by the acceptance criterion.",
                f"The application should satisfy the acceptance criterion: {text}",
                "high"
            )
        )

    # --------------------------------------------------
    # BOUNDARY SCENARIO
    # --------------------------------------------------

    if re.search(
        r"\b(minimum|maximum|length|limit|range|age|quantity|amount)\b",
        lower_text
    ):
        scenarios.append(
            _build_test_case(
                requirement_key,
                criterion_key,
                criterion_id,
                'boundary.range.validation',
                text,
                "boundary",
                f"Verify boundary conditions: {text}",
                common_precondition,
                [
                    "Navigate to the relevant application page.",
                    "Identify the configured minimum and maximum limits.",
                    "Enter a value below the minimum limit.",
                    "Enter the minimum permitted value.",
                    "Enter the maximum permitted value.",
                    "Enter a value above the maximum limit.",
                    "Verify the application response for each value."
                ],
                "Below-minimum, minimum, maximum and above-maximum values.",
                "The application should accept permitted boundary values "
                "and handle out-of-range values according to the requirement.",
                "medium"
            )
        )

    return scenarios


def generate_test_cases(
    requirement: dict,
    acceptance_criteria: list[dict]
) -> list[dict]:
    """
    Generate draft test cases from an approved requirement.

    This is a rule-based generator.
    It does not access the database.
    All generated cases require QA review.
    """

    if not requirement:
        raise ValueError("Requirement data is required.")

    if requirement.get("review_status") != "approved":
        raise ValueError(
            "Only approved requirements can generate test cases."
        )

    requirement_id = requirement.get("id")

    requirement_key = _normalize_text(
        requirement.get("requirement_key")
        or f"REQ-{requirement_id}"
    )

    if not acceptance_criteria:
        raise ValueError(
            "At least one acceptance criterion is required."
        )

    generated = []
    seen = set()

    for criterion in acceptance_criteria:

        criterion_key = _normalize_text(
            criterion.get("criterion_key") or ""
        )

        description = _normalize_text(
            criterion.get("description") or ""
        )

        if not description:
            continue

        criterion_id = criterion.get("id")

        if criterion_id is None and not criterion_key:
            raise ValueError(
                "Each acceptance criterion must have an id "
                "or a non-empty criterion_key."
            )

        scenarios = _generate_scenarios(
            requirement_key,
            criterion_key,
            description,
            criterion_id
        )

        for scenario in scenarios:

            criterion_identity = (
                scenario["criterion_id"]
                if scenario["criterion_id"] is not None
                else scenario["criterion_key"]
            )

            duplicate_key = (
                criterion_identity,
                scenario["scenario_code"],
            )

            if duplicate_key in seen:
                continue

            seen.add(duplicate_key)
            generated.append(scenario)

    return generated
