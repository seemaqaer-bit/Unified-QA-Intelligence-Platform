
import hashlib
import re


ANSI_ESCAPE_PATTERN = re.compile(
    r"\x1B\[[0-?]*[ -/]*[@-~]"
)

PLAYWRIGHT_COMMENT_PATTERN = re.compile(
    r"\s*//\s*object\.is equality",
    re.IGNORECASE
)

MEMORY_ADDRESS_PATTERN = re.compile(
    r"0x[0-9a-f]+",
    re.IGNORECASE
)

PLAYWRIGHT_TIMEOUT_PATTERN = re.compile(
    r"\btimeout:\s*\d+\s*ms\b"
    r"|\bwith timeout\s+\d+\s*ms\b",
    re.IGNORECASE
)

PLAYWRIGHT_CALL_LOG_PATTERN = re.compile(
    r"\bcall log:\s*.*$",
    re.IGNORECASE | re.DOTALL
)

HTML_DOCUMENT_PATTERN = re.compile(
    r"<html\b[^>]*>.*?</html\s*>",
    re.IGNORECASE | re.DOTALL
)


def normalize_error(error_message, stack_trace=None):
    source = error_message or stack_trace

    if not source or not source.strip():
        return None

    source = ANSI_ESCAPE_PATTERN.sub("", source)

    source = PLAYWRIGHT_COMMENT_PATTERN.sub("", source)

    source = MEMORY_ADDRESS_PATTERN.sub(
        "<memory-address>", source
    )

    # Remove complete HTML document snippets.
    source = HTML_DOCUMENT_PATTERN.sub(
        " ", source
    )

    # Remove Playwright call logs.
    source = PLAYWRIGHT_CALL_LOG_PATTERN.sub(
        " ", source
    )

    # Remove volatile timeout duration metadata.
    source = PLAYWRIGHT_TIMEOUT_PATTERN.sub(
        " ", source
    )

    source = source.lower()
    source = re.sub(r"\s+", " ", source).strip()

    return source or None


def generate_failure_fingerprint(
    framework,
    failure_category,
    error_message,
    stack_trace=None
):
    normalized_error = normalize_error(
        error_message,
        stack_trace
    )

    if normalized_error is None:
        return None

    fingerprint_data = "|".join([
        (framework or "unknown").lower().strip(),
        (failure_category or "unknown").lower().strip(),
        normalized_error
    ])

    fingerprint = hashlib.sha256(
        fingerprint_data.encode("utf-8")
    ).hexdigest()

    return {
        "fingerprint": fingerprint,
        "normalized_error": normalized_error
    }


def generate_cross_framework_fingerprint(
    failure_category,
    error_message,
    stack_trace=None
):
    """
    Generate a framework-independent fingerprint.

    Equivalent failures from Selenium, Playwright and API
    testing should produce the same fingerprint.
    """

    normalized_error = normalize_error(
        error_message,
        stack_trace
    )

    if normalized_error is None:
        return None

    normalized_category = (
        (failure_category or "unknown")
        .lower()
        .strip()
    )

    fingerprint_data = "|".join([
        normalized_category,
        normalized_error
    ])

    fingerprint = hashlib.sha256(
        fingerprint_data.encode("utf-8")
    ).hexdigest()

    return {
        "fingerprint": fingerprint,
        "normalized_error": normalized_error
    }
