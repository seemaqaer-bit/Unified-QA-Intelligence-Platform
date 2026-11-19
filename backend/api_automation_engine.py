import ipaddress
import socket
import time

from typing import Any
from urllib.parse import (
    urlsplit,
    urlunsplit,
    parse_qsl,
    urlencode,
)

import httpx
from jsonschema import Draft202012Validator
from uvicorn import config




SUPPORTED_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}

SENSITIVE_HEADERS = {
    "authorization",
    "proxy-authorization",
    "cookie",
    "set-cookie",
    "x-api-key",
}


def sanitize_url(url: str) -> str:
    """Mask query values and remove URL credentials from stored URLs."""

    try:
        parts = urlsplit(url)

        host = parts.hostname or ""

        if ":" in host:
            host = f"[{host}]"

        netloc = host

        if parts.port:
            netloc = f"{netloc}:{parts.port}"

        masked_query = urlencode([
            (key, "***")
            for key, _ in parse_qsl(
                parts.query,
                keep_blank_values=True
            )
        ])

        return urlunsplit((
            parts.scheme,
            netloc,
            parts.path,
            masked_query,
            ""
        ))

    except (ValueError, TypeError):
        return "[INVALID OR UNSAFE URL]"


def validate_public_target(hostname: str) -> None:
    """Reject localhost, private, reserved and non-public network targets."""
    host = hostname.strip().lower().rstrip(".")

    blocked_suffixes = (
        ".localhost",
        ".local",
        ".internal",
    )

    if host in {"localhost", "metadata.google.internal"} or host.endswith(blocked_suffixes):
        raise ValueError("Requests to local or internal hostnames are not allowed")

    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            records = socket.getaddrinfo(
                host,
                None,
                type=socket.SOCK_STREAM
            )
            addresses = list({
                ipaddress.ip_address(record[4][0])
                for record in records
            })
        except socket.gaierror:
            raise ValueError("Unable to resolve the request hostname")

    if not addresses:
        raise ValueError("The request hostname did not resolve to an IP address")

    if any(not address.is_global for address in addresses):
        raise ValueError("Requests to private or non-public IP addresses are not allowed")


def redact_secrets(value: str, config: dict[str, Any]) -> str:
    """Remove configured authentication and sensitive header values."""
    secrets = []

    auth_config = config.get("auth") or {}

    for key in ("token", "password"):
        secret = auth_config.get(key)
        if isinstance(secret, str) and secret:
            secrets.append(secret)

    for header_name, header_value in (config.get("headers") or {}).items():
        if str(header_name).lower() in SENSITIVE_HEADERS:
            if isinstance(header_value, str) and header_value:
                secrets.append(header_value)

    for secret in sorted(set(secrets), key=len, reverse=True):
        value = value.replace(secret, "***")

    return value
    
def get_json_path(data: Any, path: str) -> Any:
    """Resolve a simple dotted JSON path, including array indexes."""
    current = data

    for part in path.split("."):
        if isinstance(current, dict):
            if part not in current:
                raise KeyError(f"JSON field not found: {part}")
            current = current[part]

        elif isinstance(current, list):
            current = current[int(part)]

        else:
            raise KeyError(f"Cannot resolve JSON path: {path}")

    return current



def evaluate_assertion(
    assertion: dict[str, Any],
    response: httpx.Response,
    response_json: Any,
    response_time_ms: float,
) -> dict[str, Any]:

    assertion_type = assertion.get("type")

    result = {
        "type": assertion_type,
        "description": "",
        "expected": None,
        "actual": None,
        "operator": None,
        "passed": False,
        "message": "",
    }

    try:
        if assertion_type == "status_code":
            expected = assertion["expected"]
            actual = response.status_code
            operator = "equals"

            description = "Verify HTTP response status code"
            passed = actual == expected

        elif assertion_type == "response_time":
            expected = assertion["max_ms"]
            actual = round(response_time_ms, 2)
            operator = "less_than_or_equal"

            description = "Verify API response time is within the limit"
            passed = actual <= expected

        elif assertion_type == "json_schema":
            schema = assertion["schema"]

            Draft202012Validator.check_schema(schema)
            validator = Draft202012Validator(schema)
            errors = list(validator.iter_errors(response_json))

            passed = len(errors) == 0
            expected = "Response matches the JSON schema"
            actual = (
                "JSON schema validation passed"
                if passed
                else "; ".join(
                    error.message for error in errors[:5]
                )
            )
            operator = "schema_validation"

            description = "Validate response body against JSON schema"

        elif assertion_type == "json_path":
            path = assertion["path"]
            operator = assertion.get("operator", "equals")
            expected = assertion.get("expected")
            actual = get_json_path(response_json, path)

            description = f"Verify response JSON field: {path}"

            if operator == "equals":
                passed = actual == expected
            elif operator == "not_equals":
                passed = actual != expected
            elif operator == "contains":
                passed = expected in actual
            elif operator == "greater_than":
                passed = actual > expected
            elif operator == "less_than":
                passed = actual < expected
            elif operator == "exists":
                passed = True
                expected = "Field exists"
            else:
                raise ValueError(
                    f"Unsupported JSON path operator: {operator}"
                )

        elif assertion_type == "header":
            name = assertion["name"].lower()
            operator = assertion.get("operator", "equals")
            expected = assertion["expected"]
            actual = response.headers.get(name)

            description = f"Verify response header: {name}"

            if operator == "equals":
                passed = actual == expected
            elif operator == "contains":
                passed = actual is not None and expected in actual
            else:
                raise ValueError(
                    f"Unsupported header operator: {operator}"
                )

        else:
            raise ValueError(
                f"Unsupported assertion type: {assertion_type}"
            )

        result.update({
            "description": description,
            "expected": expected,
            "actual": actual,
            "operator": operator,
            "passed": passed,
        })

        if passed:
            result["message"] = (
                "Validation successful: expected and actual "
                "conditions match."
            )
        else:
            result["message"] = (
                f"Validation failed: expected {expected}, "
                f"received {actual}."
            )

    except Exception as exc:
        result["passed"] = False
        result["message"] = str(exc)

        if assertion_type == "json_path":
            result["description"] = (
                f"Verify response JSON field: "
                f"{assertion.get('path', 'unknown')}"
            )
        elif assertion_type == "header":
            result["description"] = (
                f"Verify response header: "
                f"{assertion.get('name', 'unknown')}"
            )
        elif assertion_type == "json_schema":
            result["description"] = (
                "Validate response body against JSON schema"
            )
        elif assertion_type == "status_code":
            result["description"] = (
                "Verify HTTP response status code"
            )
        elif assertion_type == "response_time":
            result["description"] = (
                "Verify API response time is within the limit"
            )

        result["expected"] = assertion.get(
            "expected",
            assertion.get("max_ms")
        )

    return result



def execute_api_test(
    config: dict[str, Any],
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """
    Execute one API test and return a normalized result.

    Supported methods:
    GET, POST, PUT, PATCH, DELETE

    Supported assertions:
    status_code, response_time, json_schema,
    json_path, header
    """

    start_time = time.perf_counter()

    test_id = str(config.get("test_id", "API-TEST-001"))
    name = str(config.get("name", "API Test"))

    method = str(config.get("method", "GET")).upper()
    url = str(config.get("url", "")).strip()

    result = {
        "test_id": test_id,
        "name": name,
        "status": "error",
        "duration_ms": 0,
        "retry_count": 0,
        "failure_category": None,
        "error_message": None,
        "stack_trace": None,
        "request_method": method,
        "request_url": sanitize_url(url) if url else "",
        "response_status_code": None,
        "response_time_ms": None,
        "assertions": [],
        "response_body": None,
        "response_body_truncated": False,
    }

    try:
        if method not in SUPPORTED_METHODS:
            raise ValueError(f"Unsupported HTTP method: {method}")

        if not url:
            raise ValueError("Request URL is required")

        parsed_url = urlsplit(url)

        if parsed_url.scheme not in {"http", "https"}:
            raise ValueError("Only HTTP and HTTPS URLs are supported")

        if not parsed_url.hostname:
            raise ValueError("A valid request hostname is required")

        if parsed_url.username or parsed_url.password:
            raise ValueError(
        "Credentials inside URLs are not allowed. "
        "Use the authentication configuration instead."
    )

# MockTransport is used by unit tests.
        if transport is None:
             validate_public_target(parsed_url.hostname)

        if parsed_url.username or parsed_url.password:
            raise ValueError(
                "Credentials inside URLs are not allowed. "
                "Use the authentication configuration instead."
            )

        headers = dict(config.get("headers") or {})
        params = dict(config.get("query_params") or {})

        auth_config = config.get("auth") or {}
        auth_type = auth_config.get("type")

        auth = None

        if auth_type == "bearer":
            token = auth_config.get("token")
            if not token:
                raise ValueError("Bearer token is required")
            headers["Authorization"] = f"Bearer {token}"

        elif auth_type == "basic":
            username = auth_config.get("username")
            password = auth_config.get("password")

            if username is None or password is None:
                raise ValueError(
                    "Basic authentication requires username and password"
                )

            auth = (username, password)

        elif auth_type not in (None, "none"):
            raise ValueError(f"Unsupported authentication type: {auth_type}")

        timeout = float(config.get("timeout_seconds", 15))

        if not 0 < timeout <= 120:
            raise ValueError("Timeout must be between 0 and 120 seconds")

        request_kwargs = {
            "method": method,
            "url": url,
            "headers": headers,
            "params": params,
            "timeout": timeout,
            "auth": auth,
            "follow_redirects": False,
        }

        if "json_body" in config:
            request_kwargs["json"] = config["json_body"]

        elif "body" in config:
            request_kwargs["content"] = config["body"]

        with httpx.Client(transport=transport) as client:
            response = client.request(**request_kwargs)

        response_time_ms = (
            time.perf_counter() - start_time
        ) * 1000

        result["response_status_code"] = response.status_code
        result["response_time_ms"] = round(response_time_ms, 2)

        content = response.content
        max_body_size = 20000

        result["response_body_truncated"] = len(content) > max_body_size

        response_text = content[:max_body_size].decode(
            response.encoding or "utf-8",
            errors="replace"
        )

        result["response_body"] = redact_secrets(
            response_text,
            config
        )

        try:
            response_json = response.json()
        except ValueError:
            response_json = None

        assertion_results = []

        for assertion in config.get("assertions", []):
            assertion_result = evaluate_assertion(
                assertion,
                response,
                response_json,
                response_time_ms,
            )
            assertion_results.append(assertion_result)

        result["assertions"] = assertion_results

        failed_assertions = [
            item for item in assertion_results
            if not item["passed"]
        ]

        if failed_assertions:
            result["status"] = "failed"
            result["failure_category"] = "assertion"
            result["error_message"] = "; ".join(
                item["message"] for item in failed_assertions
            )

        else:
            result["status"] = "passed"

    except httpx.TimeoutException as exc:
        result["status"] = "timed_out"
        result["failure_category"] = "timeout"
        result["error_message"] = f"API request timed out: {exc}"

    except httpx.RequestError as exc:
        result["status"] = "error"
        result["failure_category"] = "network"
        result["error_message"] = f"API request failed: {exc}"

    except Exception as exc:
        result["status"] = "error"
        result["failure_category"] = "configuration"
        result["error_message"] = str(exc)
        if result.get("error_message"):
            result["error_message"] = redact_secrets(
        result["error_message"],
        config
         )

    finally:
        result["duration_ms"] = round(
            (time.perf_counter() - start_time) * 1000
        )

    return result
