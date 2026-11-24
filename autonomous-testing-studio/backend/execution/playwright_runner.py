
import os
import re
import time
import uuid
import ipaddress
import socket

from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.sync_api import (
    sync_playwright,
    TimeoutError as PlaywrightTimeoutError
)


ARTIFACTS_DIR = Path(os.environ.get("ATS_ARTIFACTS_DIR") or (Path(__file__).resolve().parent / "artifacts")).expanduser().resolve()

SUPPORTED_ACTIONS = {
    "navigate",
    "fill",
    "click",
    "expect_visible",
    "expect_text",
    "expect_url"
}

SENSITIVE_SELECTOR_PATTERN = re.compile(
    r"password|passwd|secret|token|api[_-]?key",
    re.IGNORECASE
)

# Execution safety limits
MAX_EXECUTION_STEPS = 25

MIN_STEP_TIMEOUT_MS = 100
MAX_STEP_TIMEOUT_MS = 30000

MAX_EXECUTION_DURATION_MS = 180000

MAX_SELECTOR_LENGTH = 1000
MAX_TEXT_LENGTH = 10000
MAX_INPUT_VALUE_LENGTH = 10000
MAX_NAVIGATION_PATH_LENGTH = 2048


class ExecutionDeadlineExceeded(TimeoutError):
    """Raised when the complete execution deadline is exhausted."""


def get_remaining_timeout_ms(started, requested_timeout_ms=None):
    elapsed_ms = (time.perf_counter() - started) * 1000
    remaining_ms = int(MAX_EXECUTION_DURATION_MS - elapsed_ms)

    if remaining_ms <= 0:
        raise ExecutionDeadlineExceeded(
            "Maximum execution duration exceeded."
        )

    if requested_timeout_ms is None:
        return remaining_ms

    return min(requested_timeout_ms, remaining_ms)


def close_browser_resources(context, browser):
    """
    Attempt to close browser context and browser independently.
    A context cleanup failure must not prevent browser cleanup.
    """

    try:
        if context:
            context.close()
    except Exception:
        pass
    finally:
        try:
            if browser:
                browser.close()
        except Exception:
            pass


def get_origin(url):

    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(
            "Only valid HTTP or HTTPS application URLs are supported."
        )

    port = parsed.port or (
        443 if parsed.scheme == "https" else 80
    )

    return (
        parsed.scheme.lower(),
        parsed.hostname.lower(),
        port
    )

def get_websocket_origin(websocket_url):
    parsed = urlparse(websocket_url or "")

    if (
        parsed.scheme not in ("ws", "wss")
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("Invalid WebSocket URL.")

    normalized_scheme = (
        "https" if parsed.scheme == "wss" else "http"
    )

    try:
        port = parsed.port or (
            443 if normalized_scheme == "https" else 80
        )
    except ValueError as exc:
        raise ValueError("Invalid WebSocket URL.") from exc

    return (
        normalized_scheme,
        parsed.hostname.lower(),
        port,
    )

def guard_websocket_route(route, expected_origin):
    try:
        websocket_origin = get_websocket_origin(route.url)

        if websocket_origin != expected_origin:
            route.close(
                code=1008,
                reason="WebSocket origin is not authorized.",
            )
            return

        server = route.connect_to_server()

        route.on_message(server.send)
        server.on_message(route.send)

        route.on_close(server.close)
        server.on_close(route.close)

    except Exception:
        try:
            route.close(
                code=1008,
                reason="WebSocket connection rejected.",
            )
        except Exception:
            pass

def validate_application_url(application_url):

    parsed = urlparse(application_url or "")

    if (
        parsed.username
        or parsed.password
        or not parsed.hostname
        or parsed.scheme not in ("http", "https")
    ):
        raise ValueError("Invalid application URL.")

    hostname = parsed.hostname.lower()

    try:
        port = parsed.port or (
            443 if parsed.scheme == "https" else 80
        )
    except ValueError:
        raise ValueError("Invalid application URL.")

    # Allow HTTP only for explicitly supported local development hosts.
    local_hosts = {"localhost", "127.0.0.1", "::1"}

    if parsed.scheme == "http":
        if hostname not in local_hosts:
            raise ValueError(
                "HTTPS is required for remote test applications. "
                "HTTP is allowed only for local testing."
            )

        return get_origin(application_url)

    # HTTPS: reject non-public IP addresses and unsafe DNS results.
    try:
        try:
            addresses = {
                ipaddress.ip_address(hostname)
            }
        except ValueError:
            resolved = socket.getaddrinfo(
                hostname,
                port,
                type=socket.SOCK_STREAM,
            )

            addresses = {
                ipaddress.ip_address(result[4][0])
                for result in resolved
            }

        if not addresses:
            raise ValueError("No IP addresses resolved.")

        if any(
                    not address.is_global
                    or address.is_private
                    or address.is_loopback
                    or address.is_link_local
                    or address.is_multicast
                    or address.is_reserved
                    or address.is_unspecified
                    for address in addresses
                ):
            raise ValueError(
                "Application URL resolves to a non-public IP address."
            )

    except (OSError, ValueError) as exc:
        raise ValueError(
            "Application URL could not be safely validated."
        ) from exc

    return get_origin(application_url)

def build_chromium_host_resolver_args(application_url):
    """
    Validate the application's DNS destinations and pin Chromium
    to one validated address for the lifetime of this browser process.

    The original hostname remains in the navigation URL, preserving
    hostname-based TLS certificate verification.
    """
    validate_application_url(application_url)

    parsed = urlparse(application_url)
    hostname = parsed.hostname.lower()

    try:
        port = parsed.port or (
            443 if parsed.scheme == "https" else 80
        )

        # IP-literal destinations do not require DNS pinning.
        try:
            literal_ip = ipaddress.ip_address(hostname)
        except ValueError:
            literal_ip = None

        if literal_ip is not None:
            if parsed.scheme == "http":
                if not literal_ip.is_loopback:
                    raise ValueError("Unsafe local HTTP destination.")
            elif not literal_ip.is_global:
                raise ValueError("Unsafe HTTPS destination.")

            return []

        resolved = socket.getaddrinfo(
            hostname,
            port,
            type=socket.SOCK_STREAM,
        )

        addresses = {
            ipaddress.ip_address(result[4][0])
            for result in resolved
        }

        if not addresses:
            raise ValueError("No DNS addresses resolved.")

        if parsed.scheme == "https":
            if any(not address.is_global for address in addresses):
                raise ValueError("Unsafe HTTPS DNS destination.")
        else:
            # HTTP remains restricted to local development hosts.
            if hostname not in {"localhost"}:
                raise ValueError("Unsafe local HTTP hostname.")

            if any(not address.is_loopback for address in addresses):
                raise ValueError("Unsafe localhost DNS destination.")

        # Prefer IPv4 for compatibility with common local development
        # servers. Use IPv6 only when no IPv4 result is available.
        selected = sorted(
            addresses,
            key=lambda address: (
                address.version != 4,
                address.packed,
            ),
        )[0]

        selected_ip = (
            f"[{selected.compressed}]"
            if selected.version == 6
            else selected.compressed
        )

        return [
            f"--host-resolver-rules=MAP {hostname} {selected_ip}"
        ]

    except (OSError, ValueError) as exc:
        raise ValueError(
            "Application URL could not be safely pinned."
        ) from exc

def resolve_input_value(step):

    value_env = step.get("value_env")

    if value_env:

        if not re.fullmatch(r"[A-Z_][A-Z0-9_]*", value_env):
            raise ValueError(
                "Invalid environment variable reference."
            )

        value = os.environ.get(value_env)

        if not value:
            raise ValueError(
                f"Required runtime environment variable "
                f"'{value_env}' is not configured."
            )

        return value

    value = step.get("value")

    if value is None or not str(value).strip():
        raise ValueError(
            "Fill action requires an input value."
        )

    selector = str(step.get("selector", ""))

    if SENSITIVE_SELECTOR_PATTERN.search(selector):
        raise ValueError(
            "Sensitive input fields must use environment variables."
        )

    return str(value)


def resolve_relative_url(base_url, path, expected_origin):

    if (
        not isinstance(path, str)
        or not path.startswith("/")
        or path.startswith("//")
        or "\\" in path
    ):
        raise ValueError(
            "Navigation must use a safe relative application path."
        )

    target = urljoin(base_url, path)

    if get_origin(target) != expected_origin:
        raise ValueError(
            "Navigation outside the authorized application origin is blocked."
        )

    return target


def validate_execution_request(
    application_url,
    execution_steps,
    timeout_ms,
):
    """
    Validate the complete execution request before launching Chromium.
    """

    if (
        not isinstance(timeout_ms, int)
        or isinstance(timeout_ms, bool)
        or not MIN_STEP_TIMEOUT_MS <= timeout_ms <= MAX_STEP_TIMEOUT_MS
    ):
        raise ValueError(
            f"Step timeout must be between "
            f"{MIN_STEP_TIMEOUT_MS} and {MAX_STEP_TIMEOUT_MS} ms."
        )

    expected_origin = validate_application_url(application_url)

    if not isinstance(execution_steps, list) or not execution_steps:
        raise ValueError(
            "At least one execution step is required."
        )

    if len(execution_steps) > MAX_EXECUTION_STEPS:
        raise ValueError(
            f"Maximum {MAX_EXECUTION_STEPS} execution steps are allowed."
        )

    uses_runtime_secrets = False
    secret_selectors = []

    for index, step in enumerate(execution_steps, start=1):

        if not isinstance(step, dict):
            raise ValueError(
                f"Execution step {index} must be an object."
            )


        action = step.get("action")

        if not isinstance(action, str) or action not in SUPPORTED_ACTIONS:
            raise ValueError(
                f"Unsupported execution action at step {index}."
            )

        if action == "navigate":

            path = step.get("value")

            if (
                not isinstance(path, str)
                or len(path) > MAX_NAVIGATION_PATH_LENGTH
            ):
                raise ValueError(
                    f"Invalid navigation path at step {index}."
                )

            resolve_relative_url(
                application_url,
                path,
                expected_origin,
            )

        elif action in (
            "fill",
            "click",
            "expect_visible",
            "expect_text",
        ):

            selector = step.get("selector")

            if (
                not isinstance(selector, str)
                or not selector.strip()
                or len(selector) > MAX_SELECTOR_LENGTH
            ):
                raise ValueError(
                    f"Invalid selector at step {index}."
                )

            if action == "fill":

                value = resolve_input_value(step)

                if len(value) > MAX_INPUT_VALUE_LENGTH:
                    raise ValueError(
                        f"Input value exceeds the maximum length "
                        f"at step {index}."
                    )

                if step.get("value_env"):
                    uses_runtime_secrets = True
                    secret_selectors.append(selector)

            if action == "expect_text":

                expected_text = step.get("text")

                if (
                    not isinstance(expected_text, str)
                    or not expected_text.strip()
                    or len(expected_text) > MAX_TEXT_LENGTH
                ):
                    raise ValueError(
                        f"Invalid expected text at step {index}."
                    )

        elif action == "expect_url":

            expected_url = step.get("value")

            if (
                not isinstance(expected_url, str)
                or not expected_url.strip()
                or len(expected_url) > MAX_NAVIGATION_PATH_LENGTH
            ):
                raise ValueError(
                    f"Invalid expected URL at step {index}."
                )

    return (
        expected_origin,
        uses_runtime_secrets,
        secret_selectors,
    )


def execute_playwright_steps(
    application_url: str,
    execution_steps: list[dict],
    timeout_ms: int = 10000
) -> dict:
    """
    Execute approved structured Playwright actions.

    This service does not perform authorization itself.
    The API route must verify active project authorization,
    project URL, environment, and test-case approval before
    invoking this function.
    """

    started = time.perf_counter()

    execution_id = uuid.uuid4().hex

    screenshot_path = None
    trace_path = None
    error_message = None

    current_step = 0
    status = "error"

    browser = None
    context = None
    page = None

    uses_runtime_secrets = False
    secret_selectors = []
    capture_evidence = False

    try:

        (
            expected_origin,
            uses_runtime_secrets,
            secret_selectors,
        ) = validate_execution_request(
            application_url=application_url,
            execution_steps=execution_steps,
            timeout_ms=timeout_ms,
        )

        capture_evidence = not uses_runtime_secrets

        ARTIFACTS_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        with sync_playwright() as playwright:

            try:

                # Browser startup
                chromium_args = build_chromium_host_resolver_args(
                    application_url
                )

                browser = playwright.chromium.launch(
                    headless=True,
                    timeout=get_remaining_timeout_ms(started),
                    args=chromium_args,
                )

                context = browser.new_context(
                    accept_downloads=False,
                    service_workers="block"
                )

                page = context.new_page()

                def guard_request(route):

                    request_url = route.request.url

                    if request_url.startswith(("data:", "blob:")):
                        route.continue_()
                        return

                    try:
                        request_origin = get_origin(request_url)

                        if request_origin != expected_origin:
                            route.abort()
                            return

                    except ValueError:
                        route.abort()
                        return

                    route.continue_()

                # Restrict all browser network requests to the
                # authorized application origin.
                context.route("**/*", guard_request)
                context.route_web_socket(
                    "**/*",
                    lambda route: guard_websocket_route(
                        route,
                        expected_origin,
                    ),
                )

                # Start trace only when evidence is permitted.
                if capture_evidence:

                    trace_path = str(
                        ARTIFACTS_DIR / f"{execution_id}.zip"
                    )

                    context.tracing.start(
                        screenshots=True,
                        snapshots=True,
                        sources=False
                    )

                # Initial application navigation
                response = page.goto(
                    application_url,
                    wait_until="domcontentloaded",
                    timeout=get_remaining_timeout_ms(
                        started,
                        timeout_ms
                    )
                )

                if response and response.status >= 400:
                    raise RuntimeError(
                        f"Application returned HTTP {response.status}."
                    )

                # Execute approved steps
                for index, step in enumerate(
                    execution_steps,
                    start=1
                ):

                    current_step = index

                    action = step["action"]

                    if action == "navigate":

                        target = resolve_relative_url(
                            application_url,
                            step.get("value"),
                            expected_origin
                        )

                        page.goto(
                            target,
                            wait_until="domcontentloaded",
                            timeout=get_remaining_timeout_ms(
                                started,
                                timeout_ms
                            )
                        )

                    elif action == "fill":

                        value = resolve_input_value(step)

                        page.locator(
                            step["selector"]
                        ).fill(
                            value,
                            timeout=get_remaining_timeout_ms(
                                started,
                                timeout_ms
                            )
                        )

                    elif action == "click":

                        page.locator(
                            step["selector"]
                        ).click(
                            timeout=get_remaining_timeout_ms(
                                started,
                                timeout_ms
                            )
                        )

                    elif action == "expect_visible":

                        page.locator(
                            step["selector"]
                        ).wait_for(
                            state="visible",
                            timeout=get_remaining_timeout_ms(
                                started,
                                timeout_ms
                            )
                        )

                    elif action == "expect_text":

                        locator = page.locator(
                            step["selector"]
                        )

                        locator.wait_for(
                            state="visible",
                            timeout=get_remaining_timeout_ms(
                                started,
                                timeout_ms
                            )
                        )

                        actual_text = locator.inner_text(
                            timeout=get_remaining_timeout_ms(
                                started,
                                timeout_ms
                            )
                        )

                        if step["text"] not in actual_text:
                            raise AssertionError(
                                f"Expected text was not found at step {index}."
                            )

                    elif action == "expect_url":

                        expected = step["value"]

                        page.wait_for_function(
                            "(expected) => { return window.location.href.includes(expected); }",
                            arg=expected,
                            timeout=get_remaining_timeout_ms(
                                started,
                                timeout_ms
                            )
                        )

                get_remaining_timeout_ms(started)

                status = "passed"

            except ExecutionDeadlineExceeded:

                status = "timed_out"

                error_message = (
                    "Execution exceeded the maximum allowed duration "
                    f"of {MAX_EXECUTION_DURATION_MS // 1000} seconds."
                )

            except PlaywrightTimeoutError:

                status = "timed_out"

                error_message = (
                    "Execution could not start: Browser startup timed out."
                )

            except Exception as exc:

                status = "error"

                error_message = (
                    f"Execution could not start: {type(exc).__name__}."
                )

            finally:

                # Capture screenshot before browser cleanup.
                # This must happen before sync_playwright exits.
                if capture_evidence and page:

                    try:

                        screenshot_path = str(
                            ARTIFACTS_DIR / f"{execution_id}.png"
                        )

                        page.screenshot(
                            path=screenshot_path,
                            full_page=True,
                            timeout=get_remaining_timeout_ms(
                                started,
                                timeout_ms
                            )
                        )

                    except Exception:
                        screenshot_path = None

                # Stop tracing before closing the context.
                if capture_evidence and context:

                    try:
                        context.tracing.stop(
                            path=trace_path
                        )

                    except Exception:
                        trace_path = None

                elif context:

                    trace_path = None
                    screenshot_path = None

                # Cleanup happens after evidence capture.
                close_browser_resources(
                    context,
                    browser
                )

    except ExecutionDeadlineExceeded:

        status = "timed_out"

        error_message = (
            "Execution exceeded the maximum allowed duration "
            f"of {MAX_EXECUTION_DURATION_MS // 1000} seconds."
        )

    except PlaywrightTimeoutError:

        status = "timed_out"

        error_message = (
            "Execution could not start: Browser startup timed out."
        )

    except Exception as exc:

        status = "error"

        error_message = (
            f"Execution could not start: {type(exc).__name__}."
        )

    duration_ms = round(
        (time.perf_counter() - started) * 1000
    )

    return {
        "status": status,
        "error_message": error_message,
        "duration_ms": duration_ms,
        "screenshot_path": screenshot_path,
        "trace_path": trace_path,
        "evidence_suppressed_for_secrets": uses_runtime_secrets
    }

