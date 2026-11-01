
import re
from datetime import date


def _is_empty(value):
    return value is None or (
        isinstance(value, str) and not value.strip()
    )


def _validate_type(value, expected_type):
    expected_type = expected_type.lower()

    if expected_type == "string":
        return isinstance(value, str)

    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)

    if expected_type == "number":
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
        )

    if expected_type == "boolean":
        return isinstance(value, bool)

    if expected_type == "email":
        return (
            isinstance(value, str)
            and re.fullmatch(
                r"[^@\s]+@[^@\s]+\.[^@\s]+",
                value
            ) is not None
        )

    if expected_type == "phone":
        return (
            isinstance(value, str)
            and re.fullmatch(r"\+?[0-9]{10,15}", value) is not None
        )

    if expected_type == "date":
        if not isinstance(value, str):
            return False

        try:
            date.fromisoformat(value)
            return True
        except ValueError:
            return False

    return True


def _get_fix_suggestion(field, value, rule, expected):
    """
    Generate a suggested correction.
    Suggestions are not applied automatically.
    """

    if rule == "min":
        return {
            "field": field,
            "current_value": value,
            "suggested_value": expected,
            "reason": f"Value must be at least {expected}.",
            "auto_fixable": True
        }

    if rule == "max":
        return {
            "field": field,
            "current_value": value,
            "suggested_value": expected,
            "reason": f"Value must not exceed {expected}.",
            "auto_fixable": True
        }

    if rule == "type" and expected == "email":
        return {
            "field": field,
            "current_value": value,
            "suggested_value": "user@example.com",
            "reason": "Replace with a valid test email address.",
            "auto_fixable": True
        }

    if rule == "type" and expected == "phone":
        return {
            "field": field,
            "current_value": value,
            "suggested_value": "+911234567890",
            "reason": "Use a valid dummy phone number for testing.",
            "auto_fixable": True
        }

    if rule == "type" and expected == "integer":
        if isinstance(value, str):
            try:
                converted = int(value)
                return {
                    "field": field,
                    "current_value": value,
                    "suggested_value": converted,
                    "reason": "Convert the numeric string into an integer.",
                    "auto_fixable": True
                }
            except ValueError:
                pass

    if rule == "allowed_values" and expected:
        return {
            "field": field,
            "current_value": value,
            "suggested_value": expected[0],
            "reason": "Choose one of the allowed values.",
            "auto_fixable": False
        }

    return {
        "field": field,
        "current_value": value,
        "suggested_value": None,
        "reason": "Manual correction is required.",
        "auto_fixable": False
    }


def analyze_test_data(
    test_data,
    required_fields=None,
    field_rules=None
):
    if not isinstance(test_data, dict):
        raise ValueError("Test data must be a JSON object.")

    required_fields = required_fields or []
    field_rules = field_rules or {}

    missing_fields = []
    invalid_values = []
    fix_suggestions = []
    recommendations = []

    total_checks = 0
    failed_checks = 0

    # 1. Validate required fields
    for field in required_fields:
        total_checks += 1

        if field not in test_data or _is_empty(test_data.get(field)):
            missing_fields.append(field)
            failed_checks += 1

            recommendations.append(
                f"Provide a valid value for required field '{field}'."
            )

    # 2. Validate field-specific rules
    for field, rules in field_rules.items():

        if field not in test_data or _is_empty(test_data.get(field)):
            continue

        value = test_data[field]

        checks = []

        if "type" in rules:
            checks.append(("type", rules["type"]))

        if "allowed_values" in rules:
            checks.append(("allowed_values", rules["allowed_values"]))

        if "min" in rules:
            checks.append(("min", rules["min"]))

        if "max" in rules:
            checks.append(("max", rules["max"]))

        if "pattern" in rules:
            checks.append(("pattern", rules["pattern"]))

        for rule, expected in checks:
            total_checks += 1
            is_valid = True
            message = ""

            if rule == "type":
                is_valid = _validate_type(value, expected)
                message = f"Expected data type: {expected}."

            elif rule == "allowed_values":
                is_valid = value in expected
                message = "Value is not in the allowed values list."

            elif rule == "min":
                is_valid = (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and value >= expected
                )
                message = f"Value must be at least {expected}."

            elif rule == "max":
                is_valid = (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and value <= expected
                )
                message = f"Value must not exceed {expected}."

            elif rule == "pattern":
                is_valid = (
                    isinstance(value, str)
                    and re.fullmatch(expected, value) is not None
                )
                message = "Value does not match the required pattern."

            if not is_valid:
                failed_checks += 1

                invalid_values.append({
                    "field": field,
                    "value": value,
                    "rule": rule,
                    "expected": expected,
                    "message": message
                })

                suggestion = _get_fix_suggestion(
                    field,
                    value,
                    rule,
                    expected
                )

                fix_suggestions.append(suggestion)

    # 3. Calculate data quality score
    quality_score = (
        round(
            (total_checks - failed_checks) / total_checks * 100
        )
        if total_checks > 0
        else 100
    )

    # 4. Generate recommendations
    if missing_fields:
        recommendations.append(
            "Add values for all missing required fields."
        )

    if invalid_values:
        recommendations.append(
            "Review the suggested corrections for invalid values."
        )

    if not missing_fields and not invalid_values:
        recommendations.append(
            "All supplied test data passed the configured validations."
        )

    # 5. Return analysis
    return {
        "quality_score": quality_score,
        "total_checks": total_checks,
        "passed_checks": total_checks - failed_checks,
        "failed_checks": failed_checks,
        "missing_fields": missing_fields,
        "invalid_values": invalid_values,
        "fix_suggestions": fix_suggestions,
        "recommendations": list(dict.fromkeys(recommendations)),
        "analysis_status": (
            "passed" if failed_checks == 0 else "issues_found"
        )
    }
