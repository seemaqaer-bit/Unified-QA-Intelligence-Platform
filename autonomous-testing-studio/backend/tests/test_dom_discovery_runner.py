import pytest

import backend.execution.dom_discovery_runner as runner


class FakeRoute:
    def __init__(self, url):
        self.request = type("Request", (), {"url": url})()
        self.action = None

    def continue_(self):
        self.action = "continue"

    def abort(self):
        self.action = "abort"


class FakeLocator:
    def __init__(self, selector, counts):
        self.selector = selector
        self.counts = counts

    def count(self):
        return self.counts.get(self.selector, 0)

class FakeRoleLocator:
    def __init__(self, role, name, counts):
        self.role = role
        self.name = name
        self.counts = counts

    def count(self):
        return self.counts.get(
            ("role", self.role, self.name), 0
        )

class FakePage:
    def __init__(self, elements, counts=None, url="https://example.com"):
        self.elements = elements
        self.counts = counts or {}
        self.url = url
        self.route_handler = None
        self.default_timeout = None

    def goto(self, url, **kwargs):
        return type("Response", (), {"status": 200})()

    def set_default_timeout(self, timeout):
        self.default_timeout = timeout

    def wait_for_timeout(self, timeout):
        pass
    def evaluate(self, script):
        return self.elements

    def locator(self, selector):
            return FakeLocator(selector, self.counts)

    def get_by_role(self, role, name=None, exact=False):
        return FakeRoleLocator(
            role,
            name,
            self.counts,
        )

    def title(self):
        return "Test Application"


class FakeCDPSession:
    def __init__(self):
        self.event_handler = None
        self.calls = []
        self.detached = False

    def on(self, event, handler):
        self.event_handler = handler

    def send(self, method, params=None):
        self.calls.append((method, params))
        if getattr(self, "fail_method", None) == method:
            raise RuntimeError("simulated CDP failure")

    def detach(self):
        self.detached = True


class FakeContext:
    def __init__(self, page):
        self.page = page
        self.closed = False
        self.route_handler = None
        self.websocket_route_handler = None
        self.cdp_session = FakeCDPSession()

    def new_page(self):
        return self.page

    def new_cdp_session(self, page):
        return self.cdp_session

    def route(self, pattern, handler):
        self.route_handler = handler

    def route_web_socket(self, pattern, handler):
        self.websocket_route_handler = handler

    def close(self):
        self.closed = True


class FakeBrowser:
    def __init__(self, context):
        self.context = context
        self.closed = False

    def new_context(self, **kwargs):
        return self.context

    def close(self):
        self.closed = True


class FakeChromium:
    def __init__(self, browser):
        self.browser = browser

    def launch(self, **kwargs):
        return self.browser


class FakePlaywright:
    def __init__(self, browser):
        self.chromium = FakeChromium(browser)
        self.stopped = False

    def stop(self):
        self.stopped = True


class FakePlaywrightManager:
    def __init__(self, browser):
        self.browser = browser
        self.playwright = FakePlaywright(browser)

    def start(self):
        return self.playwright

    def __enter__(self):
        return self.playwright

    def __exit__(self, exc_type, exc_value, traceback):
        return False


def make_element(
    tag="input",
    element_id="email",
    name="email",
    element_type="text",
    aria_label="Email",
    labels=None,
    accessible_text="",
    data_testid="",
    aria_expanded=None,
    aria_checked=None,
    aria_selected=None,
    aria_invalid=None,
    aria_pressed=None,
    aria_hidden=None,
    aria_required=None,
    aria_disabled=None,
    aria_readonly=None,
):
    return {
        "tag": tag,
        "type": element_type,
        "id": element_id,
        "data_testid": data_testid,
        "name": name,
        "aria_label": aria_label,
        "labels": labels or [],
        "accessible_text": accessible_text,
        "role": "",
        "required": False,
        "disabled": False,
        "aria_expanded": aria_expanded,
        "aria_checked": aria_checked,
        "aria_selected": aria_selected,
        "aria_invalid": aria_invalid,
        "aria_pressed": aria_pressed,
        "aria_hidden": aria_hidden,
        "aria_required": aria_required,
        "aria_disabled": aria_disabled,
        "aria_readonly": aria_readonly,
    }


def install_fake_browser(monkeypatch, elements, counts=None, url="https://example.com"):
    page = FakePage(elements, counts, url)
    context = FakeContext(page)
    browser = FakeBrowser(context)

    manager = FakePlaywrightManager(browser)
    context.playwright_manager = manager

    monkeypatch.setattr(
        runner,
        "sync_playwright",
        lambda: manager,
    )
    monkeypatch.setattr(
        runner,
        "validate_application_url",
        lambda application_url: "https://example.com",
    )
    monkeypatch.setattr(
    runner,
    "build_chromium_host_resolver_args",
    lambda url: [
        "--host-resolver-rules=MAP example.com 93.184.216.34"
    ],
    )
    monkeypatch.setattr(
        runner,
        "get_origin",
        lambda value: "https://example.com"
        if value.startswith("https://example.com")
        else "https://other.example",
    )

    return page, context, browser


def test_sensitive_fields_are_excluded(monkeypatch):
    elements = [
        make_element(),
        make_element(
            element_id="password",
            name="password",
            element_type="password",
            aria_label="Password",
        ),
        make_element(
            element_id="auth",
            name="access_token",
            aria_label="Access token",
        ),
    ]

    page, context, browser = install_fake_browser(
        monkeypatch,
        elements,
        {
            'input[id="email"]': 1,
        },
    )

    result = runner.discover_dom_elements("https://example.com")

    assert result["status"] == "success"
    assert result["total_discovered"] == 1
    assert all(
        "password" not in str(item).lower()
        and "token" not in str(item).lower()
        for item in result["elements"]
    )
    assert context.closed
    assert browser.closed


def test_all_aria_state_values_are_preserved_in_discovery_metadata(monkeypatch):
    element = make_element(
        aria_expanded="true",
        aria_checked="mixed",
        aria_selected="false",
        aria_invalid="grammar",
        aria_pressed="true",
        aria_hidden="false",
        aria_required="true",
        aria_disabled="false",
        aria_readonly="true",
    )

    install_fake_browser(
        monkeypatch,
        [element],
        {
            'input[id="email"]': 1,
        },
    )

    result = runner.discover_dom_elements("https://example.com")

    assert result["status"] == "success"
    assert result["total_discovered"] == 1

    discovered = result["elements"][0]

    expected_aria_states = {
        "aria_expanded": "true",
        "aria_checked": "mixed",
        "aria_selected": "false",
        "aria_invalid": "grammar",
        "aria_pressed": "true",
        "aria_hidden": "false",
        "aria_required": "true",
        "aria_disabled": "false",
        "aria_readonly": "true",
    }

    for attribute, expected_value in expected_aria_states.items():
        assert discovered[attribute] == expected_value

def test_only_unique_selectors_are_verified(monkeypatch):
    elements = [
        make_element(
            element_id="email",
            name="shared",
            aria_label="Contact",
        )
    ]

    _, _, _ = install_fake_browser(
        monkeypatch,
        elements,
        {
            'input[id="email"]': 1,
            'input[name="shared"]': 2,
            'input[aria-label="Contact"]': 0,
        },
    )

    result = runner.discover_dom_elements("https://example.com")

    assert result["status"] == "success"
    candidates = result["elements"][0]["locator_candidates"]

    assert len(candidates) == 1
    assert candidates[0]["strategy"] == "id"
    assert candidates[0]["verified"] is True
    assert candidates[0]["match_count"] == 1

def test_role_locator_is_verified_when_exactly_one_match_exists(monkeypatch):
    element = make_element(
        tag="div",
        element_id="",
        name="",
        aria_label="",
        accessible_text="Login",
    )
    element["role"] = "button"

    install_fake_browser(
        monkeypatch,
        [element],
        {
            ("role", "button", "Login"): 1,
        },
    )

    result = runner.discover_dom_elements("https://example.com")

    assert result["status"] == "success"

    candidate = result["elements"][0]["locator_candidates"][0]

    assert candidate["strategy"] == "role"
    assert candidate["verified"] is True
    assert candidate["match_count"] == 1


def test_role_locator_is_unresolved_when_no_match_exists(monkeypatch):
    element = make_element(
        tag="div",
        element_id="",
        name="",
        aria_label="",
        accessible_text="Login",
    )
    element["role"] = "button"

    install_fake_browser(
        monkeypatch,
        [element],
        {
            ("role", "button", "Login"): 0,
        },
    )

    result = runner.discover_dom_elements("https://example.com")

    assert result["status"] == "success"
    assert result["elements"][0]["locator_status"] == "unresolved"
    assert result["elements"][0]["locator_candidates"] == []


def test_role_locator_is_unresolved_when_multiple_matches_exist(monkeypatch):
    element = make_element(
        tag="div",
        element_id="",
        name="",
        aria_label="",
        accessible_text="Login",
    )
    element["role"] = "button"

    install_fake_browser(
        monkeypatch,
        [element],
        {
            ("role", "button", "Login"): 2,
        },
    )

    result = runner.discover_dom_elements("https://example.com")

    assert result["status"] == "success"
    assert result["elements"][0]["locator_status"] == "unresolved"
    assert result["elements"][0]["locator_candidates"] == []

def test_cross_origin_requests_are_blocked(monkeypatch):
    _, context, _ = install_fake_browser(
        monkeypatch,
        [],
    )

    result = runner.discover_dom_elements("https://example.com")

    assert result["status"] == "success"
    assert context.route_handler is not None

    same_origin = FakeRoute("https://example.com/api")
    context.route_handler(same_origin)
    assert same_origin.action == "continue"

    external = FakeRoute("https://other.example/api")
    context.route_handler(external)
    assert external.action == "abort"

    # A cross-origin redirect target must be rejected by the same
    # request guard before the browser can follow it.
    redirected_target = FakeRoute(
        "https://other.example/redirected"
    )
    context.route_handler(redirected_target)
    assert redirected_target.action == "abort"

    assert context.websocket_route_handler is not None

    class FakeWebSocketRoute:
        url = "wss://evil.example/socket"

        def __init__(self):
            self.closed = None

        def close(self, **kwargs):
            self.closed = kwargs

    websocket = FakeWebSocketRoute()
    context.websocket_route_handler(websocket)

    assert websocket.closed is not None
    assert websocket.closed["code"] == 1008


def test_discovery_does_not_interact_with_application(monkeypatch):
    page, _, _ = install_fake_browser(
        monkeypatch,
        [make_element(data_testid="login-submit")],
        {
            'input[data-testid="login-submit"]': 1,
        },
    )

    result = runner.discover_dom_elements("https://example.com")

    assert result["status"] == "success"
    assert result["elements"][0]["data_testid"] == "login-submit"
    assert result["elements"][0]["locator_candidates"][0]["strategy"] == "data-testid"
    assert result["elements"][0]["locator_candidates"][0]["verified"] is True
    assert not hasattr(page, "click")
    assert not hasattr(page, "fill")
    assert not hasattr(page, "submit")


def test_invalid_timeout_returns_error(monkeypatch):
    result = runner.discover_dom_elements(
        "https://example.com",
        timeout_ms=0,
    )

    assert result["status"] == "error"
    assert "Invalid discovery timeout" in result["error_message"]


def test_invalid_application_url_returns_error(monkeypatch):
    monkeypatch.setattr(
        runner,
        "validate_application_url",
        lambda url: (_ for _ in ()).throw(ValueError("Invalid URL")),
    )

    result = runner.discover_dom_elements("http://invalid.example")

    assert result["status"] == "error"
    assert result["error_message"] == "DOM discovery request was rejected."

def test_cross_origin_final_page_url_is_rejected(monkeypatch):
    install_fake_browser(
        monkeypatch,
        [make_element()],
        {'input[id="email"]': 1},
        url="https://other.example/redirected",
    )

    result = runner.discover_dom_elements("https://example.com")

    assert result["status"] == "error"
    assert "origin" in result["error_message"].lower()

def test_safe_elements_after_sensitive_elements_are_not_lost(monkeypatch):
    script = runner.DOM_INSPECTION_SCRIPT

    sensitive_filter_position = script.index("sensitiveText")
    element_limit_position = script.index("results.length >= 100")

    assert sensitive_filter_position < element_limit_position

    install_fake_browser(
        monkeypatch,
        [
            make_element(
                element_id="safe-email",
                name="email",
                aria_label="Email",
            )
        ],
        {'input[id="safe-email"]': 1},
    )

    result = runner.discover_dom_elements("https://example.com")

    assert result["status"] == "success"
    assert result["total_discovered"] == 1
    assert result["elements"][0]["locator_candidates"][0]["selector"] == (
        'input[id="safe-email"]'
    )
def test_dom_inspection_script_extracts_all_supported_aria_states():
    script = runner.DOM_INSPECTION_SCRIPT

    aria_attributes = [
        "aria-expanded",
        "aria-checked",
        "aria-selected",
        "aria-invalid",
        "aria-pressed",
        "aria-hidden",
        "aria-required",
        "aria-disabled",
        "aria-readonly",
    ]

    for attribute in aria_attributes:
        assert f'getAttribute("{attribute}")' in script

def test_classify_form_controls():
    assert runner._classify_element({"tag": "input"}) == "form_control"
    assert runner._classify_element({"tag": "textarea"}) == "form_control"
    assert runner._classify_element({"tag": "select"}) == "form_control"


def test_classify_expandable_section():
    assert runner._classify_element({"tag": "summary"}) == "expandable_section"


def test_classify_navigation():
    assert runner._classify_element({"tag": "a"}) == "navigation"
    assert runner._classify_element({
        "tag": "div",
        "role": "link",
    }) == "navigation"


def test_classify_action_control():
    assert runner._classify_element({"tag": "button"}) == "action_control"
    assert runner._classify_element({
        "tag": "div",
        "role": "button",
    }) == "action_control"


def test_classify_interactive_content_fallback():
    assert runner._classify_element({"tag": "div"}) == "interactive_content"

def test_suggest_form_control_scenarios():
    result = runner._suggest_qa_scenarios({
        "element_category": "form_control",
        "type": "email",
        "required": True,
    })

    assert "Verify form control is available" in result
    assert "Verify required field validation" in result
    assert "Verify email format validation" in result


def test_suggest_numeric_input_scenarios():
    result = runner._suggest_qa_scenarios({
        "element_category": "form_control",
        "type": "number",
        "required": False,
    })

    assert "Verify numeric input validation" in result


def test_suggest_expandable_section_scenarios():
    result = runner._suggest_qa_scenarios({
        "element_category": "expandable_section",
    })

    assert len(result) == 2
    assert "Verify section expands when activated" in result


def test_suggest_navigation_scenarios():
    result = runner._suggest_qa_scenarios({
        "element_category": "navigation",
    })

    assert "Verify navigation has an accessible label" in result


def test_suggest_action_control_scenarios():
    result = runner._suggest_qa_scenarios({
        "element_category": "action_control",
    })

    assert "Verify action control is keyboard accessible" in result


def test_suggest_fallback_scenarios():
    result = runner._suggest_qa_scenarios({
        "element_category": "interactive_content",
    })

    assert len(result) == 1
    assert "keyboard accessible" in result[0]
def test_suggest_additional_aria_state_scenarios():
    result = runner._suggest_qa_scenarios({
        "element_category": "interactive_content",
        "aria_pressed": "mixed",
        "aria_hidden": "true",
        "aria_required": "true",
        "aria_disabled": "true",
        "aria_readonly": "true",
    })

    expected_scenarios = [
        "Verify partially pressed state is exposed correctly",
        "Verify hidden state is reflected in the accessibility tree",
        "Verify required state is communicated correctly",
        "Verify disabled state is communicated correctly",
        "Verify read-only state is communicated correctly",
    ]

    for scenario in expected_scenarios:
        assert scenario in result


def test_invalid_aria_state_value_generates_validation_scenario():
    result = runner._suggest_qa_scenarios({
        "element_category": "interactive_content",
        "aria_pressed": "invalid-value",
    })

    assert (
        "Verify ARIA state attribute contains a valid value"
        in result
    )


def test_data_testid_is_first_locator_candidate():
    candidates = runner._build_selector_candidates({
        "tag": "button",
        "data_testid": "login-submit",
        "id": "login-button",
    })

    assert candidates[0]["strategy"] == "data-testid"
    assert candidates[0]["selector"] == (
        'button[data-testid="login-submit"]'
    )


def test_existing_locator_priority_preserved_without_data_testid():
    candidates = runner._build_selector_candidates({
        "tag": "input",
        "id": "email",
        "name": "email",
        "aria_label": "Email address",
    })

    assert candidates[0]["strategy"] == "id"
    assert candidates[1]["strategy"] == "name"
    assert candidates[2]["strategy"] == "aria-label"
def test_role_locator_uses_accessible_name():
    candidates = runner._build_selector_candidates({
        "tag": "div",
        "role": "button",
        "accessible_text": "Login",
    })

    assert candidates[0]["strategy"] == "role"
    assert candidates[0]["selector"] == (
        'role=button[name="Login"]'
    )


def test_role_locator_prefers_aria_label():
    candidates = runner._build_selector_candidates({
        "tag": "button",
        "role": "button",
        "aria_label": "Submit Form",
        "accessible_text": "Submit",
    })

    role_candidate = next(
        candidate
        for candidate in candidates
        if candidate["strategy"] == "role"
    )

    assert role_candidate["selector"] == (
        'role=button[name="Submit Form"]'
    )


def test_role_locator_not_created_without_accessible_name():
    candidates = runner._build_selector_candidates({
        "tag": "div",
        "role": "button",
    })

    assert all(
        candidate["strategy"] != "role"
        for candidate in candidates
    )

def test_context_cleanup_failure_returns_error_and_closes_browser(monkeypatch):
    _, context, browser = install_fake_browser(
        monkeypatch,
        [make_element()],
        {'input[id="email"]': 1},
    )

    def fail_context_close():
        raise RuntimeError("sensitive internal cleanup detail")

    monkeypatch.setattr(context, "close", fail_context_close)

    result = runner.discover_dom_elements("https://example.com")

    assert result["status"] == "error"
    assert result["error_message"] == (
        "DOM discovery cleanup failed. Check server logs for details."
    )
    assert result["elements"] == []
    assert browser.closed is True


def test_browser_cleanup_failure_returns_error(monkeypatch):
    _, context, browser = install_fake_browser(
        monkeypatch,
        [make_element()],
        {'input[id="email"]': 1},
    )

    def fail_browser_close():
        raise RuntimeError("sensitive internal cleanup detail")

    monkeypatch.setattr(browser, "close", fail_browser_close)

    result = runner.discover_dom_elements("https://example.com")

    assert result["status"] == "error"
    assert result["error_message"] == (
        "DOM discovery cleanup failed. Check server logs for details."
    )
    assert result["elements"] == []
    assert context.closed is True

def test_cdp_blocks_redirect_response_and_continues_normal_response(monkeypatch):
    _, context, _ = install_fake_browser(
        monkeypatch,
        [make_element()],
        {'input[id="email"]': 1},
    )

    result = runner.discover_dom_elements("https://example.com")
    assert result["status"] == "success"

    session = context.cdp_session
    handler = session.event_handler
    assert handler is not None

    handler({
        "requestId": "redirect-1",
        "responseStatusCode": 302,
        "responseHeaders": [
            {"name": "Location", "value": "https://evil.example/"},
        ],
    })

    handler({
        "requestId": "normal-1",
        "responseStatusCode": 200,
        "responseHeaders": [],
    })

    assert ("Fetch.failRequest", {
        "requestId": "redirect-1",
        "errorReason": "BlockedByClient",
    }) in session.calls

    assert ("Fetch.continueRequest", {
        "requestId": "normal-1",
    }) in session.calls

    assert session.detached is True
    assert context.closed is True
    assert context.playwright_manager.playwright.stopped is True


def test_cdp_interception_failure_attempts_to_block_request(monkeypatch):
    _, context, _ = install_fake_browser(
        monkeypatch,
        [make_element()],
        {'input[id="email"]': 1},
    )

    result = runner.discover_dom_elements("https://example.com")
    assert result["status"] == "success"

    session = context.cdp_session
    session.fail_method = "Fetch.continueRequest"

    session.event_handler({
        "requestId": "failure-1",
        "responseStatusCode": 200,
        "responseHeaders": [],
    })

    assert ("Fetch.continueRequest", {
        "requestId": "failure-1",
    }) in session.calls

    assert ("Fetch.failRequest", {
        "requestId": "failure-1",
        "errorReason": "BlockedByClient",
    }) in session.calls

    assert session.detached is True

