import pytest
import socket

import backend.execution.playwright_runner as playwright_runner

from backend.execution.playwright_runner import (
    get_origin,
    validate_application_url,
    resolve_relative_url,
    resolve_input_value,
    build_chromium_host_resolver_args,
    validate_execution_request,
    MAX_EXECUTION_STEPS,
    MIN_STEP_TIMEOUT_MS,
    MAX_STEP_TIMEOUT_MS,
    MAX_SELECTOR_LENGTH,
    MAX_TEXT_LENGTH,
    MAX_NAVIGATION_PATH_LENGTH,
)


def test_remote_https_url_is_allowed():
    result = validate_application_url("https://example.org")

    assert result == ("https", "example.org", 443)


def test_localhost_http_is_allowed():
    result = validate_application_url("http://localhost:8010")

    assert result == ("http", "localhost", 8010)

@pytest.mark.parametrize(
    "ip_address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.0.10",
        "192.168.1.10",
        "169.254.169.254",
        "0.0.0.0",
        "224.0.0.1",
        "::1",
        "fc00::1",
        "fe80::1",
    ],
)
def test_https_url_rejects_non_public_ip_addresses(ip_address):
    host = f"[{ip_address}]" if ":" in ip_address else ip_address

    with pytest.raises(
        ValueError,
        match="safely validated|non-public|Invalid application URL",
    ):
        validate_application_url(f"https://{host}")


def test_https_hostname_rejects_private_dns_result(monkeypatch):

    def fake_getaddrinfo(host, port, type):
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("192.168.1.10", port),
            )
        ]

    monkeypatch.setattr(
        playwright_runner.socket,
        "getaddrinfo",
        fake_getaddrinfo,
    )
    monkeypatch.setattr(
    playwright_runner,
    "build_chromium_host_resolver_args",
    lambda url: [],
    )

    with pytest.raises(ValueError, match="safely validated"):
        validate_application_url("https://qa.example.org")


def test_https_hostname_rejects_mixed_public_and_private_dns_results(
    monkeypatch
):

    def fake_getaddrinfo(host, port, type):
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("93.184.216.34", port),
            ),
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("10.0.0.5", port),
            ),
        ]

    monkeypatch.setattr(
        playwright_runner.socket,
        "getaddrinfo",
        fake_getaddrinfo,
    )

    with pytest.raises(ValueError, match="safely validated"):
        validate_application_url("https://qa.example.org")


def test_https_hostname_rejects_dns_resolution_failure(monkeypatch):

    def fake_getaddrinfo(host, port, type):
        raise socket.gaierror("DNS resolution failed")

    monkeypatch.setattr(
        playwright_runner.socket,
        "getaddrinfo",
        fake_getaddrinfo,
    )

    with pytest.raises(ValueError, match="safely validated"):
        validate_application_url("https://qa.example.org")


def test_https_hostname_accepts_public_dns_result(monkeypatch):

    def fake_getaddrinfo(host, port, type):
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("93.184.216.34", port),
            )
        ]

    monkeypatch.setattr(
        playwright_runner.socket,
        "getaddrinfo",
        fake_getaddrinfo,
    )

    assert validate_application_url("https://qa.example.org") == (
        "https",
        "qa.example.org",
        443,
    )

def test_remote_http_is_rejected():
    with pytest.raises(ValueError, match="HTTPS is required"):
        validate_application_url("http://example.org")


def test_invalid_protocol_is_rejected():
    with pytest.raises(ValueError, match="Invalid application URL"):
        validate_application_url("ftp://example.org")


def test_url_with_credentials_is_rejected():
    with pytest.raises(ValueError, match="Invalid application URL"):
        validate_application_url("https://user:secret@example.org")


def test_default_https_port_is_normalized():
    assert get_origin("https://example.org") == (
        "https", "example.org", 443
    )


def test_safe_relative_navigation_is_allowed():
    result = resolve_relative_url(
        "https://example.org",
        "/login",
        ("https", "example.org", 443),
    )

    assert result == "https://example.org/login"


@pytest.mark.parametrize(
    "path",
    [
        "//evil.example/path",
        "https://evil.example/path",
        "/\\evil.example",
        "",
    ],
)
def test_unsafe_navigation_is_rejected(path):
    with pytest.raises(ValueError):
        resolve_relative_url(
            "https://example.org",
            path,
            ("https", "example.org", 443),
        )


def test_normal_input_value_is_allowed():
    result = resolve_input_value({
        "selector": "#username",
        "value": "test-user",
    })

    assert result == "test-user"


def test_sensitive_input_rejects_hardcoded_value():
    with pytest.raises(
        ValueError,
        match="environment variables",
    ):
        resolve_input_value({
            "selector": "#password",
            "value": "secret123",
        })


def test_sensitive_input_accepts_environment_variable(monkeypatch):
    monkeypatch.setenv("QA_TEST_PASSWORD", "test-secret")

    result = resolve_input_value({
        "selector": "#password",
        "value_env": "QA_TEST_PASSWORD",
    })

    assert result == "test-secret"


def test_missing_secret_environment_variable_is_rejected(monkeypatch):
    monkeypatch.delenv("QA_TEST_PASSWORD", raising=False)

    with pytest.raises(
        ValueError,
        match="not configured",
    ):
        resolve_input_value({
            "selector": "#password",
            "value_env": "QA_TEST_PASSWORD",
        })


def test_invalid_environment_variable_name_is_rejected():
    with pytest.raises(
        ValueError,
        match="Invalid environment variable",
    ):
        resolve_input_value({
            "selector": "#password",
            "value_env": "qa-password",
        })
def test_valid_execution_request():
    steps = [
        {"action": "navigate", "value": "/login"},
        {"action": "fill", "selector": "#email", "value": "qa@example.org"},
        {"action": "click", "selector": "#submit"},
        {"action": "expect_visible", "selector": "h1"},
        {"action": "expect_text", "selector": "h1", "text": "Dashboard"},
        {"action": "expect_url", "value": "/dashboard"},
    ]

    origin, uses_secrets, selectors = validate_execution_request(
        "https://example.org",
        steps,
        10000,
    )

    assert origin == ("https", "example.org", 443)
    assert uses_secrets is False
    assert selectors == []


def test_empty_execution_steps_rejected():
    with pytest.raises(ValueError, match="At least one"):
        validate_execution_request(
            "https://example.org",
            [],
            10000,
        )


def test_excessive_execution_steps_rejected():
    steps = [
        {"action": "click", "selector": "#submit"}
        for _ in range(MAX_EXECUTION_STEPS + 1)
    ]

    with pytest.raises(ValueError, match="Maximum"):
        validate_execution_request(
            "https://example.org",
            steps,
            10000,
        )


@pytest.mark.parametrize(
    "timeout",
    [
        MIN_STEP_TIMEOUT_MS - 1,
        MAX_STEP_TIMEOUT_MS + 1,
        True,
        0,
        -100,
    ],
)
def test_invalid_execution_timeout_rejected(timeout):
    with pytest.raises(ValueError, match="Step timeout"):
        validate_execution_request(
            "https://example.org",
            [{"action": "click", "selector": "#submit"}],
            timeout,
        )


def test_unsupported_action_rejected():
    with pytest.raises(ValueError, match="Unsupported execution action"):
        validate_execution_request(
            "https://example.org",
            [{"action": "delete_database"}],
            10000,
        )

@pytest.mark.parametrize(
    "action",
    [
        ["click", "delete"],
        {"unexpected": "value"},
        None,
        123,
    ],
)
        
def test_malformed_execution_action_rejected(action):
    with pytest.raises(
        ValueError,
        match="Unsupported execution action",
    ):
        validate_execution_request(
            "https://example.org",
            [{"action": action}],
            10000,
        )


def test_missing_selector_rejected():
    with pytest.raises(ValueError, match="Invalid selector"):
        validate_execution_request(
            "https://example.org",
            [{"action": "click"}],
            10000,
        )


def test_excessive_selector_length_rejected():
    with pytest.raises(ValueError, match="Invalid selector"):
        validate_execution_request(
            "https://example.org",
            [{
                "action": "click",
                "selector": "x" * (MAX_SELECTOR_LENGTH + 1),
            }],
            10000,
        )


def test_invalid_fill_value_rejected():
    with pytest.raises(ValueError, match="input value"):
        validate_execution_request(
            "https://example.org",
            [{"action": "fill", "selector": "#email"}],
            10000,
        )


def test_excessive_input_length_rejected():
    with pytest.raises(ValueError, match="maximum length"):
        validate_execution_request(
            "https://example.org",
            [{
                "action": "fill",
                "selector": "#email",
                "value": "x" * 10001,
            }],
            10000,
        )


def test_sensitive_hardcoded_password_rejected():
    with pytest.raises(ValueError, match="environment variables"):
        validate_execution_request(
            "https://example.org",
            [{
                "action": "fill",
                "selector": "#password",
                "value": "secret123",
            }],
            10000,
        )


def test_runtime_secret_is_identified(monkeypatch):
    monkeypatch.setenv("QA_PASSWORD", "test-secret")

    origin, uses_secrets, selectors = validate_execution_request(
        "https://example.org",
        [{
            "action": "fill",
            "selector": "#password",
            "value_env": "QA_PASSWORD",
        }],
        10000,
    )

    assert uses_secrets is True
    assert selectors == ["#password"]


def test_unsafe_navigation_rejected():
    with pytest.raises(ValueError, match="Navigation"):
        validate_execution_request(
            "https://example.org",
            [{
                "action": "navigate",
                "value": "https://evil.example",
            }],
            10000,
        )


def test_expected_text_length_limit():
    with pytest.raises(ValueError, match="Invalid expected text"):
        validate_execution_request(
            "https://example.org",
            [{
                "action": "expect_text",
                "selector": "h1",
                "text": "x" * (MAX_TEXT_LENGTH + 1),
            }],
            10000,
        )


def test_expected_url_length_limit():
    with pytest.raises(ValueError, match="Invalid expected URL"):
        validate_execution_request(
            "https://example.org",
            [{
                "action": "expect_url",
                "value": "/" + "x" * MAX_NAVIGATION_PATH_LENGTH,
            }],
            10000,
        )

def test_remaining_timeout_is_limited_by_overall_deadline(monkeypatch):
    monkeypatch.setattr(
        playwright_runner.time,
        "perf_counter",
        lambda: 179.5,
    )

    result = playwright_runner.get_remaining_timeout_ms(
        started=0,
        requested_timeout_ms=10000,
    )

    assert result == 500


def test_expired_execution_deadline_raises_exception(monkeypatch):
    monkeypatch.setattr(
        playwright_runner.time,
        "perf_counter",
        lambda: 180.1,
    )

    with pytest.raises(
        playwright_runner.ExecutionDeadlineExceeded
    ):
        playwright_runner.get_remaining_timeout_ms(started=0)


def test_invalid_request_does_not_start_playwright(monkeypatch):
    def unexpected_playwright_start():
        raise AssertionError(
            "Playwright must not start for an invalid request."
        )

    monkeypatch.setattr(
        playwright_runner,
        "sync_playwright",
        unexpected_playwright_start,
    )

    result = playwright_runner.execute_playwright_steps(
        application_url="https://example.org",
        execution_steps=[
            {"action": "unsupported_action"}
        ],
        timeout_ms=10000,
    )

    assert result["status"] == "error"
    assert "ValueError" in result["error_message"]


def test_startup_deadline_returns_timed_out(monkeypatch, tmp_path):
    class FakeChromium:
        def launch(self, **kwargs):
            raise playwright_runner.ExecutionDeadlineExceeded()

    class FakePlaywrightManager:
        def __enter__(self):
            class FakePlaywright:
                chromium = FakeChromium()

            return FakePlaywright()

        def __exit__(self, exc_type, exc_value, traceback):
            return False

    monkeypatch.setattr(
        playwright_runner,
        "sync_playwright",
        lambda: FakePlaywrightManager(),
    )

    monkeypatch.setattr(
        playwright_runner,
        "ARTIFACTS_DIR",
        tmp_path,
    )

    result = playwright_runner.execute_playwright_steps(
        application_url="https://example.org",
        execution_steps=[
            {"action": "click", "selector": "#submit"}
        ],
        timeout_ms=10000,
    )

    assert result["status"] == "timed_out"
    assert "180 seconds" in result["error_message"]


def test_browser_cleanup_attempted_when_context_close_fails():
    class FakeContext:
        def close(self):
            raise RuntimeError("Context close failed")
        def route_web_socket(self, *args):
            self.websocket_route = args

    class FakeBrowser:
        closed = False

        def close(self):
            self.closed = True

    browser = FakeBrowser()

    playwright_runner.close_browser_resources(
        FakeContext(),
        browser,
    )

    assert browser.closed is True
def test_failure_captures_evidence_before_browser_cleanup(
    monkeypatch,
    tmp_path,
):
    class FakeResponse:
        status = 200

    class FakeTracing:
        def __init__(self, context):
            self.context = context
            self.started = False
            self.stopped = False

        def start(self, **kwargs):
            self.started = True

        def stop(self, path):
            assert not self.context.closed
            self.stopped = True

    class FakeLocator:
        def click(self, **kwargs):
            raise RuntimeError("Simulated click failure")

    class FakePage:
        def __init__(self, context):
            self.context = context
            self.screenshot_captured = False

        def goto(self, *args, **kwargs):
            return FakeResponse()

        def locator(self, selector):
            return FakeLocator()

        def screenshot(self, **kwargs):
            assert not self.context.closed
            self.screenshot_captured = True

    class FakeContext:
        def __init__(self):
            self.closed = False
            self.tracing = FakeTracing(self)
            self.page = FakePage(self)

        def route(self, *args):
            pass

        def new_page(self):
            return self.page

        def close(self):
            self.closed = True

    class FakeTracing:
        def __init__(self, context):
            self.context = context
            self.started = False
            self.stopped = False

        def start(self, **kwargs):
            self.started = True

        def stop(self, path):
            assert not self.context.closed
            self.stopped = True


    class FakeContext:
        def __init__(self):
            self.closed = False
            self.tracing = FakeTracing(self)
            self.page = FakePage(self)
            self.websocket_route = None

        def route(self, *args):
            pass

        def route_web_socket(self, *args):
            self.websocket_route = args

        def new_page(self):
            return self.page

        def close(self):
            self.closed = True

    class FakeBrowser:
        def __init__(self):
            self.context = FakeContext()

        def new_context(self, **kwargs):
            return self.context

        def close(self):
            pass

    class FakeChromium:
        def __init__(self):
            self.browser = FakeBrowser()

        def launch(self, **kwargs):
            return self.browser

    class FakePlaywrightManager:
        def __init__(self):
            self.chromium = FakeChromium()

        def __enter__(self):
            class FakePlaywright:
                pass

            playwright = FakePlaywright()
            playwright.chromium = self.chromium
            return playwright

        def __exit__(self, exc_type, exc_value, traceback):
            return False

    manager = FakePlaywrightManager()

    monkeypatch.setattr(
        playwright_runner,
        "sync_playwright",
        lambda: manager,
    )

    monkeypatch.setattr(
        playwright_runner,
        "ARTIFACTS_DIR",
        tmp_path,
    )

    result = playwright_runner.execute_playwright_steps(
        application_url="https://example.org",
        execution_steps=[
            {"action": "click", "selector": "#submit"}
        ],
    )

    context = manager.chromium.browser.context

    assert result["status"] == "error"
    assert result["screenshot_path"] is not None
    assert result["trace_path"] is not None
    assert context.websocket_route is not None

    assert context.page.screenshot_captured is True
    assert context.tracing.stopped is True
    assert context.closed is True


@pytest.mark.parametrize(
    "url,expected",
    [
        (
            "wss://qa.example.org/socket",
            ("https", "qa.example.org", 443),
        ),
        (
            "ws://localhost:8000/socket",
            ("http", "localhost", 8000),
        ),
        (
            "wss://qa.example.org:8443/socket",
            ("https", "qa.example.org", 8443),
        ),
    ],
)
def test_get_websocket_origin_normalizes_valid_urls(url, expected):
    assert playwright_runner.get_websocket_origin(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "http://qa.example.org/socket",
        "https://qa.example.org/socket",
        "javascript://qa.example.org/socket",
        "wss://user:password@qa.example.org/socket",
        "wss://qa.example.org:invalid/socket",
        "",
    ],
)
def test_get_websocket_origin_rejects_invalid_urls(url):
    with pytest.raises(ValueError):
        playwright_runner.get_websocket_origin(url)


def test_websocket_guard_rejects_cross_origin():
    class FakeRoute:
        url = "wss://evil.example.org/socket"

        def __init__(self):
            self.closed = None

        def close(self, **kwargs):
            self.closed = kwargs

    route = FakeRoute()

    playwright_runner.guard_websocket_route(
        route,
        ("https", "qa.example.org", 443),
    )

    assert route.closed["code"] == 1008


def test_websocket_guard_connects_same_origin_and_forwards_messages():
    class FakeServer:
        def __init__(self):
            self.message_handler = None
            self.close_handler = None

        def send(self, message):
            self.sent_message = message

        def on_message(self, callback):
            self.message_handler = callback

        def on_close(self, callback):
            self.close_handler = callback

        def close(self):
            self.closed = True

    class FakeRoute:
        url = "wss://qa.example.org/socket"

        def __init__(self):
            self.server = FakeServer()
            self.message_handler = None
            self.close_handler = None

        def connect_to_server(self):
            return self.server

        def on_message(self, callback):
            self.message_handler = callback

        def on_close(self, callback):
            self.close_handler = callback

        def send(self, message):
            self.sent_message = message

        def close(self, **kwargs):
            self.closed = kwargs

    route = FakeRoute()

    playwright_runner.guard_websocket_route(
        route,
        ("https", "qa.example.org", 443),
    )

    assert route.message_handler is not None
    assert route.server.message_handler is not None
    assert route.close_handler is not None
    assert route.server.close_handler is not None

    route.message_handler("client-message")
    assert route.server.sent_message == "client-message"

    route.server.message_handler("server-message")
    assert route.sent_message == "server-message"


def test_websocket_guard_fails_closed_when_connection_fails():
    class FakeRoute:
        url = "wss://qa.example.org/socket"

        def __init__(self):
            self.closed = None

        def connect_to_server(self):
            raise RuntimeError("Connection failed")

        def close(self, **kwargs):
            self.closed = kwargs

    route = FakeRoute()

    playwright_runner.guard_websocket_route(
        route,
        ("https", "qa.example.org", 443),
    )

    assert route.closed["code"] == 1008
def test_chromium_dns_pinning_accepts_public_ip(monkeypatch):
    monkeypatch.setattr(
        playwright_runner,
        "validate_application_url",
        lambda url: ("https", "example.com", 443),
    )

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda hostname, port, type: [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("93.184.216.34", port),
            )
        ],
    )

    result = build_chromium_host_resolver_args(
        "https://example.com"
    )

    assert result == [
        "--host-resolver-rules=MAP example.com 93.184.216.34"
    ]



def test_chromium_dns_pinning_rejects_dns_rebinding_to_metadata_ip(
    monkeypatch,
):
    dns_results = [
        [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("93.184.216.34", 443),
            )
        ],
        [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("169.254.169.254", 443),
            )
        ],
    ]

    calls = []

    def fake_getaddrinfo(hostname, port, type):
        calls.append((hostname, port))
        if not dns_results:
            raise AssertionError("Unexpected additional DNS lookup.")
        return dns_results.pop(0)

    monkeypatch.setattr(
        playwright_runner.socket,
        "getaddrinfo",
        fake_getaddrinfo,
    )

    with pytest.raises(ValueError):
        build_chromium_host_resolver_args(
            "https://example.com"
        )

    assert calls == [
        ("example.com", 443),
        ("example.com", 443),
    ]
    assert dns_results == []

def test_chromium_dns_pinning_rejects_private_ip(monkeypatch):
    monkeypatch.setattr(
        playwright_runner,
        "validate_application_url",
        lambda url: ("https", "example.com", 443),
    )

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda hostname, port, type: [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("10.0.0.5", port),
            )
        ],
    )

    with pytest.raises(ValueError):
        build_chromium_host_resolver_args(
            "https://example.com"
        )


def test_chromium_dns_pinning_rejects_mixed_public_private_ips(monkeypatch):
    monkeypatch.setattr(
        playwright_runner,
        "validate_application_url",
        lambda url: ("https", "example.com", 443),
    )

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda hostname, port, type: [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("93.184.216.34", port),
            ),
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("192.168.1.10", port),
            ),
        ],
    )

    with pytest.raises(ValueError):
        build_chromium_host_resolver_args(
            "https://example.com"
        )


def test_chromium_dns_pinning_rejects_dns_failure(monkeypatch):
    monkeypatch.setattr(
        playwright_runner,
        "validate_application_url",
        lambda url: ("https", "example.com", 443),
    )

    def fail_dns(*args, **kwargs):
        raise socket.gaierror("DNS lookup failed")

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        fail_dns,
    )

    with pytest.raises(ValueError):
        build_chromium_host_resolver_args(
            "https://example.com"
        )


def test_chromium_dns_pinning_allows_localhost_loopback(monkeypatch):
    monkeypatch.setattr(
        playwright_runner,
        "validate_application_url",
        lambda url: ("http", "localhost", 80),
    )

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda hostname, port, type: [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("127.0.0.1", port),
            )
        ],
    )

    result = build_chromium_host_resolver_args(
        "http://localhost:8000"
    )

    assert result == [
        "--host-resolver-rules=MAP localhost 127.0.0.1"
    ]


def test_chromium_dns_pinning_rejects_non_loopback_localhost(monkeypatch):
    monkeypatch.setattr(
        playwright_runner,
        "validate_application_url",
        lambda url: ("http", "localhost", 80),
    )

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda hostname, port, type: [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("10.0.0.5", port),
            )
        ],
    )

    with pytest.raises(ValueError):
        build_chromium_host_resolver_args(
            "http://localhost:8000"
        )
def test_chromium_dns_pinning_supports_public_ipv6(monkeypatch):
    monkeypatch.setattr(
        playwright_runner,
        "validate_application_url",
        lambda url: ("https", "example.com", 443),
    )

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda hostname, port, type: [
            (
                socket.AF_INET6,
                socket.SOCK_STREAM,
                6,
                "",
                ("2606:4700:4700::1111", port, 0, 0),
            )
        ],
    )

    result = build_chromium_host_resolver_args(
        "https://example.com"
    )

    assert result == [
        "--host-resolver-rules=MAP example.com [2606:4700:4700::1111]"
    ]


def test_chromium_dns_pinning_rejects_private_ipv6(monkeypatch):
    monkeypatch.setattr(
        playwright_runner,
        "validate_application_url",
        lambda url: ("https", "example.com", 443),
    )

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda hostname, port, type: [
            (
                socket.AF_INET6,
                socket.SOCK_STREAM,
                6,
                "",
                ("fd00::1", port, 0, 0),
            )
        ],
    )

    with pytest.raises(ValueError):
        build_chromium_host_resolver_args(
            "https://example.com"
        )


def test_chromium_dns_pinning_rejects_empty_dns_results(monkeypatch):
    monkeypatch.setattr(
        playwright_runner,
        "validate_application_url",
        lambda url: ("https", "example.com", 443),
    )

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda hostname, port, type: [],
    )

    with pytest.raises(ValueError):
        build_chromium_host_resolver_args(
            "https://example.com"
        )


def test_chromium_dns_pinning_prefers_ipv4(monkeypatch):
    monkeypatch.setattr(
        playwright_runner,
        "validate_application_url",
        lambda url: ("https", "example.com", 443),
    )

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda hostname, port, type: [
            (
                socket.AF_INET6,
                socket.SOCK_STREAM,
                6,
                "",
                ("2606:4700:4700::1111", port, 0, 0),
            ),
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("93.184.216.34", port),
            ),
        ],
    )

    result = build_chromium_host_resolver_args(
        "https://example.com"
    )

    assert result == [
        "--host-resolver-rules=MAP example.com 93.184.216.34"
    ]