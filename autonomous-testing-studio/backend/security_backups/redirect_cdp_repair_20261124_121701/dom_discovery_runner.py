import json
import logging
import re
import time
from urllib.parse import urlsplit, urlunsplit

from playwright.sync_api import sync_playwright

from backend.execution.playwright_runner import (
    validate_application_url,
    build_chromium_host_resolver_args,
    get_origin,
    guard_websocket_route,
)




MAX_DISCOVERY_DURATION_MS = 30000
MAX_DISCOVERED_ELEMENTS = 100
MAX_ATTRIBUTE_LENGTH = 300
MAX_LABELS_PER_ELEMENT = 10
MAX_TOTAL_LABEL_TEXT_LENGTH = 1000
logger = logging.getLogger(__name__)


SENSITIVE_PATTERN = re.compile(
    r"password|passwd|secret|token|api[_-]?key|credential",
    re.IGNORECASE,
)


DOM_INSPECTION_SCRIPT = r"""
() => {
    
    const MAX_DOM_NODES_TO_INSPECT = 5000;
    const MAX_DISCOVERED_ELEMENTS = 100;

    const interactiveSelector =
        'input, textarea, select, button, a[href], summary, [role="button"], [role="textbox"], [role="link"], [role="menuitem"], [role="tab"], [role="checkbox"], [role="radio"], [role="switch"], [role="option"], [role="combobox"], [role="listbox"], [role="searchbox"], [role="slider"], [role="spinbutton"], [role="treeitem"], [role="gridcell"], [role="menuitemcheckbox"], [role="menuitemradio"], [tabindex]:not([tabindex="-1"]), [onclick]';

    const results = [];
    const walker = document.createTreeWalker(
        document.body,
        NodeFilter.SHOW_ELEMENT
    );

    for (
        let element = walker.nextNode(), inspected = 0;
        element &&
        inspected < MAX_DOM_NODES_TO_INSPECT &&
        results.length < MAX_DISCOVERED_ELEMENTS;
        element = walker.nextNode(), inspected++
        ) {
        if (!element.matches(interactiveSelector)) {
            continue;
        }


        const tag = element.tagName.toLowerCase();
        const type = (
            element.getAttribute("type") || ""
        ).toLowerCase();

        if (
            type === "password" ||
            type === "hidden" ||
            type === "file"
        ) {
            continue;
        }

        const labels = element.labels
        ? Array.from(element.labels)
            .slice(0, 10)
            .map(label => (
                label.innerText || ""
            ).trim().slice(0, 200))
            .filter(Boolean)
        : [];

        const ariaLabel = (
            element.getAttribute("aria-label") || ""
        ).slice(0, 200).trim();

        const labelledByIds = (
            element.getAttribute("aria-labelledby") || ""
        ).trim().split(/\s+/).filter(Boolean);

        const labelledByText = labelledByIds
            .map(referenceId => {
                const referencedElement = document.getElementById(referenceId);
                return referencedElement
                    ? (referencedElement.innerText || "").slice(0, 200).trim()
                    : "";
            })
            .filter(Boolean)
            .join(" ")
            .slice(0, 200);

        
        const titleText = (
            element.getAttribute("title") || ""
        ).slice(0, 200).trim();

        let accessibleText = "";

        if (
            tag === "button" ||
            tag === "a" ||
            tag === "summary" ||
            element.hasAttribute("role") ||
            element.hasAttribute("tabindex") ||
            element.hasAttribute("onclick")
        ) {
            accessibleText = (
                element.innerText || ""
            ).slice(0, 200).trim();
        }

        const totalLabelLength = labels.reduce(
                (total, label) => total + label.length,
                0
            );

            if (totalLabelLength > 1000) {
                continue;
            }
        const accessibleName = (
            ariaLabel ||
            labelledByText ||
            labels.join(" ") ||
            accessibleText ||
            titleText
        ).trim().slice(0, 200);

        const id = (
        element.getAttribute("id") || ""
        ).slice(0, 300);

        const name = (
            element.getAttribute("name") || ""
        ).slice(0, 300);

        const dataTestId = (
            element.getAttribute("data-testid") || ""
        ).trim().slice(0, 300);

        const sensitiveText = [
            type,
            id,
            name,
            dataTestId,
            ariaLabel,
            labelledByText,
            titleText,
            accessibleText,
            ...labels
        ].join(" ");

        if (/password|passwd|secret|token|api[_-]?key|credential/i.test(sensitiveText)) {
            continue;
        }

        if (results.length >= 100) break;

        results.push({
            tag,
            type,
            id,
            name,
            data_testid: dataTestId,
            aria_label: ariaLabel,
            labels,
            accessible_text: accessibleText.slice(0, 200),
            role: (
                element.getAttribute("role") || ""
            ).slice(0, 100),
            required: Boolean(element.required),
            disabled: Boolean(
                element.disabled ||
                element.getAttribute("aria-disabled") === "true"
            ),
            readonly: Boolean(
                element.readOnly ||
                element.getAttribute("aria-readonly") === "true"
            ),
            aria_expanded: element.getAttribute("aria-expanded"),
            aria_checked: element.getAttribute("aria-checked"),
            aria_selected: element.getAttribute("aria-selected"),
            aria_invalid: element.getAttribute("aria-invalid"),
            aria_pressed: element.getAttribute("aria-pressed"),
            aria_hidden: element.getAttribute("aria-hidden"),
            aria_required: element.getAttribute("aria-required"),
            aria_disabled: element.getAttribute("aria-disabled"),
            aria_readonly: element.getAttribute("aria-readonly"),
            tabindex: element.hasAttribute("tabindex")
                ? element.tabIndex
                : null,
            tabindex_attribute: element.getAttribute("tabindex"),
            accessible_name: accessibleName,
            has_accessible_name: Boolean(accessibleName)
        });
    }

    return results;
}
"""


def _safe_text(value):
    if not isinstance(value, str):
        return ""

    return value.strip()[:MAX_ATTRIBUTE_LENGTH]


def _is_sensitive(element):
    values = [
        element.get("type", ""),
        element.get("id", ""),
        element.get("name", ""),
        element.get("data_testid", ""),
        element.get("aria_label", ""),
        element.get("accessible_text", ""),
        element.get("accessible_name", ""),
    ]

    values.extend(element.get("labels", []))

    return any(
        SENSITIVE_PATTERN.search(str(value))
        for value in values
    )

def _classify_element(element):
    tag = str(element.get("tag", "")).lower()
    role = str(element.get("role", "")).lower()

    form_control_roles = {
        "textbox",
        "searchbox",
        "checkbox",
        "radio",
        "switch",
        "combobox",
        "listbox",
        "option",
        "slider",
        "spinbutton",
    }

    if tag in {"input", "textarea", "select"}:
        return "form_control"

    if role in form_control_roles:
        return "form_control"

    if tag == "summary":
        return "expandable_section"

    if tag == "a" or role in {"link", "tab"}:
        return "navigation"

    if tag == "button" or role in {
        "button",
        "menuitem",
        "menuitemcheckbox",
        "menuitemradio",
    }:
        return "action_control"

    if role == "treeitem":
        return "navigation"

    return "interactive_content"

def _suggest_qa_scenarios(element):
    category = element.get("element_category", "")
    input_type = str(element.get("type", "")).lower()
    required = bool(element.get("required"))
    disabled = bool(element.get("disabled"))
    readonly = bool(element.get("readonly"))

    scenarios = []

    if disabled:
        scenarios.append("Verify control is displayed in disabled state")
        scenarios.append("Verify disabled control cannot be activated")

    elif readonly:
        scenarios.append("Verify control is displayed in read-only state")
        scenarios.append("Verify read-only control cannot be edited")

    elif category == "form_control":
        scenarios.append("Verify form control is available")

        if required:
            scenarios.append("Verify required field validation")

        if input_type == "email":
            scenarios.extend([
                "Verify valid email format is accepted",
                "Verify invalid email format is rejected",
            ])
            scenarios.append("Verify email format validation")

        elif input_type == "number":
            scenarios.extend([
                "Verify valid numeric input is accepted",
                "Verify invalid numeric input is rejected",
                "Verify numeric boundary validation",
            ])
            scenarios.append("Verify numeric input validation")

        elif input_type == "checkbox":
            scenarios.append("Verify checkbox selection and deselection")

        elif input_type == "radio":
            scenarios.append("Verify radio button selection behaviour")

        elif input_type == "date":
            scenarios.append("Verify date input validation")

        elif input_type == "search":
            scenarios.append("Verify search input accepts search text")

        else:
            scenarios.append("Verify valid and invalid input handling")

    elif category == "expandable_section":
        scenarios.extend([
            "Verify section expands when activated",
            "Verify section collapses when activated again",
        ])

    elif category == "navigation":
        scenarios.extend([
            "Verify navigation element is keyboard accessible",
            "Verify navigation has an accessible label",
        ])

    elif category == "action_control":
        scenarios.extend([
            "Verify action control is keyboard accessible",
            "Verify action control has an accessible name",
        ])

    else:
        scenarios.append(
            "Verify interactive element is keyboard accessible"
        )

    # Accessibility-focused informational scenarios
    interactive_categories = {
        "form_control",
        "expandable_section",
        "navigation",
        "action_control",
        "interactive_content",
    }

    if (
        category in interactive_categories
        and element.get("has_accessible_name") is False
    ):
        scenarios.append(
            "Verify interactive element has an accessible name"
        )

    aria_expanded = str(element.get("aria_expanded", "")).strip().lower()
    if aria_expanded == "true":
        scenarios.append("Verify expanded state is exposed correctly")
    elif aria_expanded == "false":
        scenarios.append("Verify collapsed state is exposed correctly")

    aria_checked = str(element.get("aria_checked", "")).strip().lower()
    if aria_checked == "true":
        scenarios.append("Verify checked state is exposed correctly")
    elif aria_checked == "false":
        scenarios.append("Verify unchecked state is exposed correctly")
    elif aria_checked == "mixed":
        scenarios.append("Verify partially checked state is exposed correctly")

    aria_selected = str(element.get("aria_selected", "")).strip().lower()
    if aria_selected == "true":
        scenarios.append("Verify selected state is exposed correctly")
    elif aria_selected == "false":
        scenarios.append("Verify unselected state is exposed correctly")
    aria_state_rules = {
        "aria_expanded": {"true", "false"},
        "aria_checked": {"true", "false", "mixed"},
        "aria_selected": {"true", "false"},
        "aria_invalid": {"true", "false", "grammar", "spelling"},
        "aria_pressed": {"true", "false", "mixed"},
        "aria_hidden": {"true", "false"},
        "aria_required": {"true", "false"},
        "aria_disabled": {"true", "false"},
        "aria_readonly": {"true", "false"},
    }

    for attribute, allowed_values in aria_state_rules.items():
        raw_value = element.get(attribute)

        if raw_value is not None:
            normalized_value = str(raw_value).strip().lower()

            if normalized_value not in allowed_values:
                scenarios.append(
                    "Verify ARIA state attribute contains a valid value"
                )
                break

    aria_invalid = str(element.get("aria_invalid", "")).strip().lower()

    if aria_invalid == "true":
        scenarios.append(
            "Verify invalid state is communicated to assistive technology"
        )
    elif aria_invalid == "false":
        scenarios.append(
            "Verify valid state is communicated to assistive technology"
        )
    elif aria_invalid == "grammar":
        scenarios.append(
            "Verify grammar error state is communicated to assistive technology"
        )
    elif aria_invalid == "spelling":
        scenarios.append(
            "Verify spelling error state is communicated to assistive technology"
        )

    aria_pressed = str(element.get("aria_pressed", "")).strip().lower()
    if aria_pressed == "true":
        scenarios.append("Verify pressed state is exposed correctly")
    elif aria_pressed == "false":
        scenarios.append("Verify not-pressed state is exposed correctly")
    elif aria_pressed == "mixed":
        scenarios.append("Verify partially pressed state is exposed correctly")

    aria_hidden = str(element.get("aria_hidden", "")).strip().lower()
    if aria_hidden == "true":
        scenarios.append(
            "Verify hidden state is reflected in the accessibility tree"
        )
    elif aria_hidden == "false":
        scenarios.append(
            "Verify element is exposed in the accessibility tree"
        )

    aria_required = str(element.get("aria_required", "")).strip().lower()
    if aria_required == "true":
        scenarios.append("Verify required state is communicated correctly")
    elif aria_required == "false":
        scenarios.append("Verify optional state is communicated correctly")

    aria_disabled = str(element.get("aria_disabled", "")).strip().lower()
    if aria_disabled == "true":
        scenarios.append("Verify disabled state is communicated correctly")
    elif aria_disabled == "false":
        scenarios.append("Verify enabled state is communicated correctly")

    aria_readonly = str(element.get("aria_readonly", "")).strip().lower()
    if aria_readonly == "true":
        scenarios.append("Verify read-only state is communicated correctly")
    elif aria_readonly == "false":
        scenarios.append("Verify editable state is communicated correctly")

    tag = str(element.get("tag", "")).strip().lower()
    role = str(element.get("role", "")).strip().lower()

    custom_interactive_roles = {
        "button",
        "checkbox",
        "radio",
        "switch",
        "textbox",
        "searchbox",
        "combobox",
        "listbox",
        "slider",
        "spinbutton",
        "link",
        "menuitem",
        "menuitemcheckbox",
        "menuitemradio",
        "tab",
        "treeitem",
        "option",
    }

    native_focusable_tags = {
        "button",
        "input",
        "select",
        "textarea",
        "summary",
        "a",
    }

    if (
        role in custom_interactive_roles
        and tag not in native_focusable_tags
        and element.get("tabindex_attribute") is None
    ):
        scenarios.append(
            "Review keyboard focusability of custom interactive element"
        )

    is_custom_interactive = (
        role in custom_interactive_roles
        and tag not in native_focusable_tags
    )

    if is_custom_interactive:
        if role == "button":
            scenarios.append(
                "Verify custom button supports Enter and Space keyboard activation"
            )
        elif role == "link":
            scenarios.append(
                "Verify custom link supports Enter keyboard activation"
            )
        elif role in {"checkbox", "switch", "menuitemcheckbox"}:
            scenarios.append(
                "Verify custom control supports Space key state toggling"
            )
        elif role in {"radio", "menuitemradio"}:
            scenarios.append(
                "Verify custom radio control supports expected arrow-key navigation"
            )
        elif role == "menuitem":
            scenarios.append(
                "Verify custom menu item supports arrow-key navigation and keyboard activation"
            )
        elif role == "tab":
            scenarios.append(
                "Verify tab supports expected arrow-key navigation and selection"
            )
        elif role in {"listbox", "option"}:
            scenarios.append(
                "Verify custom list selection supports expected keyboard navigation"
            )
        elif role == "treeitem":
            scenarios.append(
                "Verify tree item supports expected arrow-key navigation"
            )
        elif role == "combobox":
            scenarios.append(
                "Verify custom combobox supports arrow-key navigation, Enter selection, and Escape dismissal"
            )
        elif role == "slider":
            scenarios.append(
                "Verify custom slider supports arrow keys and Home/End boundary navigation"
            )
        elif role == "spinbutton":
            scenarios.append(
                "Verify custom spinbutton supports arrow-key value adjustment and Home/End boundaries"
            )
        elif role == "textbox":
            scenarios.append(
                "Verify custom textbox supports expected keyboard text editing and navigation"
            )
        elif role == "searchbox":
            scenarios.append(
                "Verify custom searchbox supports keyboard text editing and expected search activation"
            )

    tabindex_attribute = element.get("tabindex_attribute")

    if tabindex_attribute is not None:
        normalized_tabindex = str(tabindex_attribute).strip()

        if not re.fullmatch(r"[+-]?\d+", normalized_tabindex):
            scenarios.append(
                "Verify tabindex attribute contains a valid integer value"
            )

    tabindex = element.get("tabindex")

    tabindex_attribute_valid = (
        tabindex_attribute is None
        or re.fullmatch(r"[+-]?\d+", str(tabindex_attribute).strip()) is not None
    )

    if (
        tabindex_attribute_valid
        and isinstance(tabindex, (int, float))
        and not isinstance(tabindex, bool)
    ):
        if tabindex > 0:
            scenarios.append(
                "Review positive tabindex because it may disrupt the natural keyboard focus order"
            )

        if tabindex >= 0:
            scenarios.append(
                "Verify element participates in the expected keyboard focus order"
            )
        elif tabindex == -1:
            scenarios.append(
                "Verify element supports programmatic focus without entering the normal Tab sequence"
            )
    return list(dict.fromkeys(scenarios))


def _build_selector_candidates(element):
    tag = element["tag"]

    attributes = (
        ("data-testid", element.get("data_testid")),
        ("id", element.get("id")),
        ("name", element.get("name")),
        ("aria-label", element.get("aria_label")),
        
    )

    candidates = []

    for attribute, value in attributes:
        value = _safe_text(value)

        if not value:
            continue

        selector = (
            f'{tag}[{attribute}={json.dumps(value)}]'
        )

        candidates.append({
            "selector": selector,
            "strategy": attribute,
        })

    role = _safe_text(element.get("role"))
    accessible_name = _safe_text(
        element.get("accessible_name")
        or element.get("aria_label") or element.get("accessible_text")
    )

    if role and accessible_name:
        candidates.append({
            "selector": (
                f'role={role}[name={json.dumps(accessible_name)}]'
            ),
            "strategy": "role",
        })

    if not candidates:
        candidates.append({
            "selector": tag,
            "strategy": "tag",
        })
    return candidates


def _safe_display_url(url):
    """Remove query parameters and fragments before returning URLs."""
    if not isinstance(url, str) or not url:
        return ""

    parsed = urlsplit(url)

    return urlunsplit((
        parsed.scheme,
        parsed.netloc,
        parsed.path,
        "",
        "",
    ))


def discover_dom_elements(
    application_url: str,
    timeout_ms: int = MAX_DISCOVERY_DURATION_MS,
) -> dict:
    """
    Inspect visible interactive DOM elements without interacting
    with the application or collecting input values.

    Authorization must be verified by the calling API before
    this function is invoked.
    """

    started = time.perf_counter()

    browser = None
    context = None
    cdp_session = None
    playwright = None
    result = None

    try:
        if (
            isinstance(timeout_ms, bool)
            or not isinstance(timeout_ms, int)
            or timeout_ms <= 0
        ):
            raise ValueError("Invalid discovery timeout.")

        timeout_ms = min(
            timeout_ms,
            MAX_DISCOVERY_DURATION_MS,
        )

        expected_origin = validate_application_url(
            application_url
        )

        playwright = sync_playwright().start()


        chromium_args = build_chromium_host_resolver_args(
            application_url
        )

        browser = playwright.chromium.launch(
            headless=True,
            timeout=timeout_ms,
            args=chromium_args,
        )

        context = browser.new_context(
            accept_downloads=False,
            service_workers="block",
        )

        page = context.new_page()

        def guard_request(route):
            request_url = route.request.url

            if request_url.startswith(("data:", "blob:")):
                route.continue_()
                return

            try:
                if get_origin(request_url) != expected_origin:
                    route.abort()
                    return
            except ValueError:
                route.abort()
                return

            route.continue_()

        context.route("**/*", guard_request)
        context.route_web_socket(
            "**/*",
            lambda route: guard_websocket_route(
                route,
                expected_origin,
            ),
        )

        remaining_ms = timeout_ms - int(
            (time.perf_counter() - started) * 1000
        )

        if remaining_ms <= 0:
            raise TimeoutError(
                "DOM discovery deadline exceeded."
            )

        response = page.goto(
            application_url,
            wait_until="domcontentloaded",
            timeout=remaining_ms,
        )

        if response and response.status >= 400:
            raise RuntimeError(
                f"Application returned HTTP {response.status}."
            )

        if get_origin(page.url) != expected_origin:
            raise ValueError(
                "Final page URL origin mismatch."
            )

        remaining_ms = timeout_ms - int(
            (time.perf_counter() - started) * 1000
        )

        if remaining_ms <= 0:
            raise TimeoutError(
                "DOM discovery deadline exceeded."
            )

        page.set_default_timeout(
            min(5000, remaining_ms)
        )

        # Allow client-side React components to render.
        remaining_ms = timeout_ms - int(
            (time.perf_counter() - started) * 1000
        )

        if remaining_ms <= 0:
            raise TimeoutError(
                "DOM discovery deadline exceeded."
            )

        page.wait_for_timeout(
            min(1000, remaining_ms)
        )

        raw_elements = page.evaluate(
            DOM_INSPECTION_SCRIPT
        )

        discovered = []

        for element in raw_elements[:MAX_DISCOVERED_ELEMENTS]:

            if _is_sensitive(element):
                continue

            metadata = {
                "tag": element["tag"],
                "type": _safe_text(element.get("type")),
                "data_testid": _safe_text(element.get("data_testid")),
                "labels": [
                    _safe_text(label)
                    for label in element.get("labels", [])
                    if _safe_text(label)
                ],
                "accessible_text": _safe_text(
                    element.get("accessible_text")
                ),
                "role": _safe_text(element.get("role")),
                "element_category": _classify_element(element),
                "required": bool(element.get("required")),
                "disabled": bool(element.get("disabled")),
                "readonly": bool(element.get("readonly")),
                "aria_expanded": _safe_text(element.get("aria_expanded")),
                "aria_checked": _safe_text(element.get("aria_checked")),
                "aria_selected": _safe_text(element.get("aria_selected")),
                "aria_invalid": _safe_text(element.get("aria_invalid")),
                "aria_pressed": _safe_text(element.get("aria_pressed")),
                "aria_hidden": _safe_text(element.get("aria_hidden")),
                "aria_required": _safe_text(element.get("aria_required")),
                "aria_disabled": _safe_text(element.get("aria_disabled")),
                "aria_readonly": _safe_text(element.get("aria_readonly")),
                "tabindex": element.get("tabindex"),
                "tabindex_attribute": _safe_text(element.get("tabindex_attribute")),
                "accessible_name": _safe_text(element.get("accessible_name")),
                "has_accessible_name": bool(
                    element.get("has_accessible_name")
                ),

            }
            metadata["suggested_scenarios"] = _suggest_qa_scenarios(metadata)
            verified_candidates = []

            for candidate in _build_selector_candidates(element):

                remaining_ms = timeout_ms - int(
                    (time.perf_counter() - started) * 1000
                )

                if remaining_ms <= 0:
                    raise TimeoutError(
                        "DOM discovery deadline exceeded."
                    )

                try:
                    if candidate["strategy"] == "role":
                        role = _safe_text(element.get("role"))
                        accessible_name = _safe_text(
                            element.get("accessible_name")
                            or element.get("aria_label")
                            or element.get("accessible_text")
                        )

                        count = page.get_by_role(
                            role,
                            name=accessible_name,
                            exact=True,
                        ).count()
                    else:
                        count = page.locator(
                            candidate["selector"]
                        ).count()

                    if count == 1:
                        verified_candidates.append({
                            **candidate,
                            "match_count": 1,
                            "verified": True,
                        })

                except Exception:
                    continue

            discovered.append({
                **metadata,
                "locator_candidates": verified_candidates,
                "locator_status": (
                    "verified"
                    if verified_candidates
                    else "unresolved"
                ),
            })

        verified_count = sum(
            1
            for item in discovered
            if item["locator_status"] == "verified"
        )

        result = {
            "status": "success",
            "application_url": _safe_display_url(application_url),
            "page_title": page.title()[:200],
            "page_url": _safe_display_url(page.url),
            "total_discovered": len(discovered),
            "verified_count": verified_count,
            "unresolved_count": (
                len(discovered) - verified_count
            ),
            "elements": discovered,
            "duration_ms": int(
                (time.perf_counter() - started) * 1000
            ),
            "message": "DOM discovery completed.",
        }

            chromium_args = build_chromium_host_resolver_args(
                application_url
            )

            browser = playwright.chromium.launch(
                headless=True,
                timeout=timeout_ms,
                args=chromium_args,
            )

            context = browser.new_context(
                accept_downloads=False,
                service_workers="block",
            )

            page = context.new_page()

            def guard_request(route):
                request_url = route.request.url

                if request_url.startswith(("data:", "blob:")):
                    route.continue_()
                    return

                try:
                    if get_origin(request_url) != expected_origin:
                        route.abort()
                        return
                except ValueError:
                    route.abort()
                    return

                route.continue_()

            context.route("**/*", guard_request)
            context.route_web_socket(
                "**/*",
                lambda route: guard_websocket_route(
                    route,
                    expected_origin,
                ),
            )

            # Inspect every network response before Chromium can follow
            # an HTTP redirect. DOM Discovery intentionally rejects all
            # redirect responses, including same-origin redirects.
            cdp_session = context.new_cdp_session(page)

            def handle_paused_response(event):
                request_id = event.get("requestId")

                try:
                    status = event.get("responseStatusCode")
                    headers = event.get("responseHeaders") or []

                    has_location = any(
                        str(header.get("name", "")).lower() == "location"
                        for header in headers
                    )

                    is_redirect = (
                        isinstance(status, int)
                        and status in {300, 301, 302, 303, 305, 307, 308}
                        and has_location
                    )

                    if is_redirect:
                        cdp_session.send(
                            "Fetch.failRequest",
                            {
                                "requestId": request_id,
                                "errorReason": "BlockedByClient",
                            },
                        )
                        return

                    cdp_session.send(
                        "Fetch.continueRequest",
                        {"requestId": request_id},
                    )

                except Exception:
                    logger.exception(
                        "DOM discovery response interception failed."
                    )

                    # Never release a paused request if inspection or
                    # continuation fails.
                    if request_id:
                        try:
                            cdp_session.send(
                                "Fetch.failRequest",
                                {
                                    "requestId": request_id,
                                    "errorReason": "BlockedByClient",
                                },
                            )
                        except Exception:
                            logger.exception(
                                "DOM discovery failed to abort a paused request."
                            )

            cdp_session.on(
                "Fetch.requestPaused",
                handle_paused_response,
            )

            cdp_session.send(
                "Fetch.enable",
                {
                    "patterns": [
                        {
                            "urlPattern": "*",
                            "requestStage": "Response",
                        }
                    ]
                },
            )

            remaining_ms = timeout_ms - int(
                (time.perf_counter() - started) * 1000
            )

            if remaining_ms <= 0:
                raise TimeoutError(
                    "DOM discovery deadline exceeded."
                )

            response = page.goto(
                application_url,
                wait_until="domcontentloaded",
                timeout=remaining_ms,
            )

            if response and response.status >= 400:
                raise RuntimeError(
                    f"Application returned HTTP {response.status}."
                )

            if get_origin(page.url) != expected_origin:
                raise ValueError(
                    "Final page URL origin mismatch."
                )

            remaining_ms = timeout_ms - int(
                (time.perf_counter() - started) * 1000
            )

            if remaining_ms <= 0:
                raise TimeoutError(
                    "DOM discovery deadline exceeded."
                )

            page.set_default_timeout(
                min(5000, remaining_ms)
            )

            # Allow client-side React components to render.
            remaining_ms = timeout_ms - int(
                (time.perf_counter() - started) * 1000
            )

            if remaining_ms <= 0:
                raise TimeoutError(
                    "DOM discovery deadline exceeded."
                )

            page.wait_for_timeout(
                min(1000, remaining_ms)
            )

            raw_elements = page.evaluate(
                DOM_INSPECTION_SCRIPT
            )

            discovered = []

            for element in raw_elements[:MAX_DISCOVERED_ELEMENTS]:

                if _is_sensitive(element):
                    continue

                metadata = {
                    "tag": element["tag"],
                    "type": _safe_text(element.get("type")),
                    "data_testid": _safe_text(element.get("data_testid")),
                    "labels": [
                        _safe_text(label)
                        for label in element.get("labels", [])
                        if _safe_text(label)
                    ],
                    "accessible_text": _safe_text(
                        element.get("accessible_text")
                    ),
                    "role": _safe_text(element.get("role")),
                    "element_category": _classify_element(element),
                    "required": bool(element.get("required")),
                    "disabled": bool(element.get("disabled")),
                    "readonly": bool(element.get("readonly")),
                    "aria_expanded": _safe_text(element.get("aria_expanded")),
                    "aria_checked": _safe_text(element.get("aria_checked")),
                    "aria_selected": _safe_text(element.get("aria_selected")),
                    "aria_invalid": _safe_text(element.get("aria_invalid")),
                    "aria_pressed": _safe_text(element.get("aria_pressed")),
                    "aria_hidden": _safe_text(element.get("aria_hidden")),
                    "aria_required": _safe_text(element.get("aria_required")),
                    "aria_disabled": _safe_text(element.get("aria_disabled")),
                    "aria_readonly": _safe_text(element.get("aria_readonly")),
                    "tabindex": element.get("tabindex"),
                    "tabindex_attribute": _safe_text(element.get("tabindex_attribute")),
                    "accessible_name": _safe_text(element.get("accessible_name")),
                    "has_accessible_name": bool(
                        element.get("has_accessible_name")
                    ),

                }
                metadata["suggested_scenarios"] = _suggest_qa_scenarios(metadata)
                verified_candidates = []

                for candidate in _build_selector_candidates(element):

                    remaining_ms = timeout_ms - int(
                        (time.perf_counter() - started) * 1000
                    )

                    if remaining_ms <= 0:
                        raise TimeoutError(
                            "DOM discovery deadline exceeded."
                        )

                    try:
                        if candidate["strategy"] == "role":
                            role = _safe_text(element.get("role"))
                            accessible_name = _safe_text(
                                element.get("accessible_name")
                                or element.get("aria_label")
                                or element.get("accessible_text")
                            )

                            count = page.get_by_role(
                                role,
                                name=accessible_name,
                                exact=True,
                            ).count()
                        else:
                            count = page.locator(
                                candidate["selector"]
                            ).count()

                        if count == 1:
                            verified_candidates.append({
                                **candidate,
                                "match_count": 1,
                                "verified": True,
                            })

                    except Exception:
                        continue

                discovered.append({
                    **metadata,
                    "locator_candidates": verified_candidates,
                    "locator_status": (
                        "verified"
                        if verified_candidates
                        else "unresolved"
                    ),
                })

            verified_count = sum(
                1
                for item in discovered
                if item["locator_status"] == "verified"
            )

            result = {
                "status": "success",
                "application_url": _safe_display_url(application_url),
                "page_title": page.title()[:200],
                "page_url": _safe_display_url(page.url),
                "total_discovered": len(discovered),
                "verified_count": verified_count,
                "unresolved_count": (
                    len(discovered) - verified_count
                ),
                "elements": discovered,
                "duration_ms": int(
                    (time.perf_counter() - started) * 1000
                ),
                "message": "DOM discovery completed.",
            }

    except ValueError as exc:
        safe_messages = {
            "Invalid discovery timeout.": "Invalid discovery timeout.",
            "Final page URL origin mismatch.": "Final page URL origin mismatch.",
        }

        error_message = safe_messages.get(
            str(exc),
            "DOM discovery request was rejected.",
        )

        logger.warning(
            "DOM discovery validation rejected: %s",
            type(exc).__name__,
        )

        result = {
            "status": "error",
            "error_message": error_message,
            "duration_ms": int(
                (time.perf_counter() - started) * 1000
            ),
            "elements": [],
        }

    except Exception:
        logger.exception("DOM discovery failed.")
        result = {
            "status": "error",
            "error_message": "DOM discovery failed. Check server logs for details.",
            "duration_ms": int(
                (time.perf_counter() - started) * 1000
            ),
            "elements": [],
        }

    finally:
        cleanup_failed = False

        # All Playwright resources must be closed before stopping the
        # Playwright manager/event loop.
        try:
            if cdp_session:
                cdp_session.detach()
        except Exception:
            cleanup_failed = True
            logger.exception(
                "DOM discovery CDP session cleanup failed."
            )

        try:
            if context:
                context.close()
        except Exception:
            cleanup_failed = True
            logger.exception(
                "DOM discovery browser context cleanup failed."
            )

        try:
            if browser:
                browser.close()
        except Exception:
            cleanup_failed = True
            logger.exception(
                "DOM discovery browser cleanup failed."
            )

        try:
            if playwright:
                playwright.stop()
        except Exception:
            cleanup_failed = True
            logger.exception(
                "DOM discovery Playwright cleanup failed."
            )

    if cleanup_failed:
        return {
            "status": "error",
            "error_message": (
                "DOM discovery cleanup failed. "
                "Check server logs for details."
            ),
            "duration_ms": int(
                (time.perf_counter() - started) * 1000
            ),
            "elements": [],
        }

    return result
























