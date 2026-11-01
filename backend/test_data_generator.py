
import random
import re
from datetime import date, timedelta
from typing import Any


# --------------------------------------------------
# 1. GET FIELDS
# --------------------------------------------------

def _get_fields(required_fields, field_rules):

    fields = list(dict.fromkeys(
        required_fields + list(field_rules.keys())
    ))

    if not fields:
        raise ValueError(
            "Please provide required_fields or field_rules."
        )

    return fields


# --------------------------------------------------
# 2. GENERATE FIELD VALUE
# --------------------------------------------------

def _generate_value(field, rule, mode="valid"):

    data_type = rule.get("type", "string")
    minimum = rule.get("min")
    maximum = rule.get("max")
    allowed_values = rule.get("allowed_values")

    if allowed_values:
        return random.choice(allowed_values)

    if data_type == "integer":

        low = int(minimum) if minimum is not None else 1
        high = int(maximum) if maximum is not None else 100

        if low > high:
            raise ValueError(
                f"Invalid min/max configuration for '{field}'."
            )

        return random.randint(low, high)

    if data_type == "number":

        low = float(minimum) if minimum is not None else 1
        high = float(maximum) if maximum is not None else 100

        if low > high:
            raise ValueError(
                f"Invalid min/max configuration for '{field}'."
            )

        return round(random.uniform(low, high), 2)

    if data_type == "boolean":
        return random.choice([True, False])

    if data_type == "email":
        return f"{field}{random.randint(1, 9999)}@example.com"

    if data_type == "phone":
        return f"+9112345{random.randint(10000, 99999)}"

    if data_type == "date":

        start = date.today()

        return (
            start + timedelta(days=random.randint(0, 365))
        ).isoformat()

    if data_type == "string":

        value = f"Test_{field}_{random.randint(100, 9999)}"

        min_length = rule.get("min_length")
        max_length = rule.get("max_length")

        if min_length is not None:
            value = value.ljust(int(min_length), "x")

        if max_length is not None:
            value = value[:int(max_length)]

        return value

    raise ValueError(
        f"Unsupported data type '{data_type}' for field '{field}'."
    )


# --------------------------------------------------
# 3. GENERATE VALID RECORD
# --------------------------------------------------

def _generate_valid_record(fields, field_rules):

    record = {}

    for field in fields:

        rule = field_rules.get(field, {})

        record[field] = _generate_value(field, rule)

    return record


# --------------------------------------------------
# 4. GENERATE INVALID VALUE
# --------------------------------------------------

def _make_invalid(record, fields, field_rules, index):

    field = fields[index % len(fields)]

    rule = field_rules.get(field, {})

    data_type = rule.get("type", "string")

    if rule.get("allowed_values"):

        allowed = rule["allowed_values"]

        record[field] = "__INVALID_VALUE__"

        if record[field] in allowed:
            record[field] = "__NOT_ALLOWED__"

    elif data_type == "integer":
        record[field] = "not-an-integer"

    elif data_type == "number":
        record[field] = "not-a-number"

    elif data_type == "boolean":
        record[field] = "not-a-boolean"

    elif data_type == "email":
        record[field] = "invalid-email"

    elif data_type == "phone":
        record[field] = "abc123"

    elif data_type == "date":
        record[field] = "not-a-date"

    else:
        record[field] = ""

    return record


# --------------------------------------------------
# 5. GENERATE BOUNDARY RECORD
# --------------------------------------------------

def _generate_boundary_record(fields, field_rules, index):

    record = _generate_valid_record(fields, field_rules)

    boundary_index = index % 4

    for field in fields:

        rule = field_rules.get(field, {})

        data_type = rule.get("type")

        if data_type not in ("integer", "number"):
            continue

        minimum = rule.get("min")
        maximum = rule.get("max")

        if minimum is not None and maximum is not None:

            boundary_values = [
                minimum,
                maximum,
                minimum - 1,
                maximum + 1
            ]

            value = boundary_values[boundary_index]

        elif minimum is not None:

            value = (
                minimum
                if boundary_index % 2 == 0
                else minimum - 1
            )

        elif maximum is not None:

            value = (
                maximum
                if boundary_index % 2 == 0
                else maximum + 1
            )

        else:

            value = (
                0 if boundary_index % 2 == 0 else 1
            )

        if data_type == "integer":
            value = int(value)
        else:
            value = float(value)

        record[field] = value

    return record


# --------------------------------------------------
# 6. GENERATE TEST DATA
# --------------------------------------------------

def generate_test_data(
    test_type: str,
    count: int,
    required_fields: list[str],
    field_rules: dict[str, dict[str, Any]]
):

    if test_type not in (
        "valid",
        "invalid",
        "boundary",
        "random"
    ):

        raise ValueError(
            "test_type must be valid, invalid, boundary, or random."
        )

    if count < 1 or count > 100:

        raise ValueError(
            "count must be between 1 and 100."
        )

    fields = _get_fields(required_fields, field_rules)

    records = []

    for index in range(count):

        if test_type == "valid":

            record = _generate_valid_record(
                fields,
                field_rules
            )

        elif test_type == "invalid":

            record = _generate_valid_record(
                fields,
                field_rules
            )

            record = _make_invalid(
                record,
                fields,
                field_rules,
                index
            )

        elif test_type == "boundary":

            record = _generate_boundary_record(
                fields,
                field_rules,
                index
            )

        else:

            if random.choice([True, False]):

                record = _generate_valid_record(
                    fields,
                    field_rules
                )

            else:

                record = _generate_valid_record(
                    fields,
                    field_rules
                )

                record = _make_invalid(
                    record,
                    fields,
                    field_rules,
                    index
                )

        records.append(record)

    return {
        "test_type": test_type,
        "total_records": len(records),
        "fields": fields,
        "records": records
    }


# --------------------------------------------------
# 7. VALIDATE TEST DATA
# --------------------------------------------------

def validate_test_data(
    records: list[dict[str, Any]],
    required_fields: list[str],
    field_rules: dict[str, dict[str, Any]]
):

    if not isinstance(records, list):
        raise ValueError("Records must be a list.")

    if not records:
        raise ValueError("Please provide at least one record.")

    fields = _get_fields(required_fields, field_rules)

    results = []

    passed_checks = 0

    total_checks = len(records) * len(fields)

    valid_records = 0

    email_pattern = re.compile(
        r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"
    )

    for index, record in enumerate(records):

        errors = []

        if not isinstance(record, dict):

            errors.append({
                "field": "record",
                "value": str(record),
                "message": "Record must be a JSON object."
            })

        else:

            for field in fields:

                rule = field_rules.get(field, {})

                data_type = rule.get("type", "string")

                value = record.get(field)

                valid = True

                message = ""

                # Required field validation

                if value is None or value == "":

                    valid = False

                    message = "Required field is missing or empty."

                # Integer validation

                elif data_type == "integer":

                    valid = (
                        isinstance(value, int)
                        and not isinstance(value, bool)
                    )

                    message = "Invalid integer value."

                # Number validation

                elif data_type == "number":

                    valid = (
                        isinstance(value, (int, float))
                        and not isinstance(value, bool)
                    )

                    message = "Invalid number value."

                # String validation

                elif data_type == "string":

                    valid = isinstance(value, str)

                    message = "Invalid string value."

                # Boolean validation

                elif data_type == "boolean":

                    valid = isinstance(value, bool)

                    message = "Invalid boolean value."

                # Email validation

                elif data_type == "email":

                    valid = (
                        isinstance(value, str)
                        and bool(email_pattern.fullmatch(value))
                    )

                    message = "Invalid email address."

                # Phone validation

                elif data_type == "phone":

                    valid = (
                        isinstance(value, str)
                        and bool(re.fullmatch(r"\+?\d{10,15}", value))
                    )

                    message = "Invalid phone number."

                # Date validation

                elif data_type == "date":

                    try:

                        if not isinstance(value, str):
                            raise ValueError()

                        date.fromisoformat(value)

                    except ValueError:

                        valid = False

                    message = "Invalid date. Expected YYYY-MM-DD."

                else:

                    valid = False

                    message = f"Unsupported data type: {data_type}"

                # Numeric range validation

                if valid and data_type in ("integer", "number"):

                    minimum = rule.get("min")

                    maximum = rule.get("max")

                    if minimum is not None and value < minimum:

                        valid = False

                        message = (
                            f"Value is below minimum {minimum}."
                        )

                    elif maximum is not None and value > maximum:

                        valid = False

                        message = (
                            f"Value exceeds maximum {maximum}."
                        )

                # String length validation

                if valid and data_type == "string":

                    min_length = rule.get("min_length")

                    max_length = rule.get("max_length")

                    if (
                        min_length is not None
                        and len(value) < min_length
                    ):

                        valid = False

                        message = (
                            f"Length is below minimum {min_length}."
                        )

                    elif (
                        max_length is not None
                        and len(value) > max_length
                    ):

                        valid = False

                        message = (
                            f"Length exceeds maximum {max_length}."
                        )

                # Allowed values validation

                allowed_values = rule.get("allowed_values")

                if valid and allowed_values:

                    if value not in allowed_values:

                        valid = False

                        message = (
                            "Value is not in the allowed values list."
                        )

                # Count validation results

                if valid:

                    passed_checks += 1

                else:

                    errors.append({
                        "field": field,
                        "value": value,
                        "message": message
                    })

        status = "valid" if not errors else "invalid"

        if status == "valid":

            valid_records += 1

        results.append({
            "record_number": index + 1,
            "status": status,
            "errors": errors
        })

    invalid_records = len(records) - valid_records

    quality_score = round(
        (passed_checks / total_checks) * 100
    ) if total_checks else 100

    return {
        "total_records": len(records),
        "valid_records": valid_records,
        "invalid_records": invalid_records,
        "quality_score": quality_score,
        "results": results
    }
