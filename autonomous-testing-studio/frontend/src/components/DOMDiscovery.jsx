import { useState } from "react";
import "./DOMDiscovery.css";
import { apiFetch } from "../services/apiClient";

function DOMDiscovery({ projectId }) {
  const [timeoutMs, setTimeoutMs] = useState(30000);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  async function handleDiscovery() {
    if (!projectId) {
      setError("Please select a project first.");
      return;
    }

    setLoading(true);
    setError("");
    setResult(null);

    try {
      const response = await apiFetch(
        `/api/projects/${encodeURIComponent(projectId)}/dom-discovery`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ timeout_ms: timeoutMs }),
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          typeof data.detail === "string"
            ? data.detail
            : "DOM discovery failed."
        );
      }

      setResult(data.discovery);
    } catch (err) {
      setError(err.message || "Unable to complete DOM discovery.");
    } finally {
      setLoading(false);
    }
  }

  const elements = Array.isArray(result?.elements)
    ? result.elements
    : [];

  const columns = [
    ...new Set(elements.flatMap((element) => Object.keys(element))),
  ];

  const ariaStateRules = {
    aria_expanded: ["true", "false"],
    aria_checked: ["true", "false", "mixed"],
    aria_selected: ["true", "false"],
    aria_invalid: ["true", "false", "grammar", "spelling"],
    aria_pressed: ["true", "false", "mixed"],
    aria_hidden: ["true", "false"],
    aria_required: ["true", "false"],
    aria_disabled: ["true", "false"],
    aria_readonly: ["true", "false"],
  };

  const missingAccessibleNameElements = elements.filter((element) =>
    element.has_accessible_name === false &&
    [
      "form_control",
      "expandable_section",
      "navigation",
      "action_control",
    ].includes(element.element_category)
  );

  const invalidAriaStateElements = elements
    .map((element) => {
      const invalidStates = Object.entries(ariaStateRules)
        .filter(([field, allowed]) => {
          const value = element[field];

          return value !== null &&
            value !== undefined &&
            !allowed.includes(String(value).trim().toLowerCase());
        })
        .map(([field, allowed]) => ({
          attribute: field,
          value: element[field],
          allowed_values: allowed,
        }));

      return {
        ...element,
        invalid_aria_states: invalidStates,
      };
    })
    .filter((element) => element.invalid_aria_states.length > 0);

  const invalidAriaAttributeSummary = Object.keys(ariaStateRules).map((attribute) => ({
    attribute,
    count: invalidAriaStateElements.reduce(
      (total, element) =>
        total + element.invalid_aria_states.filter(
          (state) => state.attribute === attribute
        ).length,
      0
    ),
    affected_elements: invalidAriaStateElements.filter(
      (element) =>
        element.invalid_aria_states.some(
          (state) => state.attribute === attribute
        )
    ).length,
  })).filter((item) => item.count > 0);

  const accessibilitySummary = {
    named: elements.filter(
      (element) => element.has_accessible_name === true
    ).length,
    missingNames: elements.filter((element) =>
      element.has_accessible_name === false &&
      [
        "form_control",
        "expandable_section",
        "navigation",
        "action_control",
      ].includes(element.element_category)
    ).length,
    ariaStates: elements.filter((element) =>
      [
        "aria_expanded",
        "aria_checked",
        "aria_selected",
        "aria_invalid",
        "aria_pressed",
        "aria_hidden",
        "aria_required",
        "aria_disabled",
        "aria_readonly",
      ]
        .some((field) => element[field] !== null && element[field] !== undefined)
    ).length,
    invalidAriaStates: elements.filter((element) => {
      return Object.entries(ariaStateRules).some(([field, allowed]) => {
        const value = element[field];

        return value !== null &&
          value !== undefined &&
          !allowed.includes(String(value).trim().toLowerCase());
      });
    }).length,
    keyboardTabbable: elements.filter(
      (element) =>
        typeof element.tabindex === "number" &&
        element.tabindex >= 0 &&
        (
          element.tabindex_attribute === null ||
          element.tabindex_attribute === undefined ||
          /^[+-]?\d+$/.test(String(element.tabindex_attribute).trim())
        )
    ).length,
    programmaticFocusOnly: elements.filter(
      (element) =>
        element.tabindex_attribute !== null &&
        element.tabindex_attribute !== undefined &&
        String(element.tabindex_attribute).trim() === "-1"
    ).length,
    positiveTabindex: elements.filter(
      (element) =>
        typeof element.tabindex === "number" &&
        element.tabindex > 0 &&
        element.tabindex_attribute !== null &&
        element.tabindex_attribute !== undefined &&
        /^[+-]?\d+$/.test(String(element.tabindex_attribute).trim())
    ).length,
    invalidTabindex: elements.filter(
      (element) =>
        element.tabindex_attribute !== null &&
        element.tabindex_attribute !== undefined &&
        !/^[+-]?\d+$/.test(String(element.tabindex_attribute).trim())
    ).length,
    customInteractiveWithoutTabindex: elements.filter((element) => {
      const customRoles = [
        "button", "checkbox", "radio", "switch",
        "textbox", "searchbox", "combobox", "listbox",
        "slider", "spinbutton", "link", "menuitem",
        "menuitemcheckbox", "menuitemradio", "tab",
        "treeitem", "option"
      ];

      const nativeFocusableTags = [
        "button", "input", "select", "textarea", "summary", "a"
      ];

      return customRoles.includes(
        String(element.role || "").trim().toLowerCase()
      ) &&
        !nativeFocusableTags.includes(
          String(element.tag || "").trim().toLowerCase()
        ) &&
        (element.tabindex_attribute === null ||
         element.tabindex_attribute === undefined);
    }).length,
    keyboardActivationReview: elements.filter((element) =>
      (element.suggested_scenarios || []).some((scenario) =>
        /keyboard activation|space key state toggling/i.test(String(scenario))
      )
    ).length,
    keyboardNavigationReview: elements.filter((element) =>
      (element.suggested_scenarios || []).some((scenario) =>
        /(?:arrow-key navigation|keyboard navigation)/i.test(String(scenario))
      )
    ).length,
  };

  const priorityRecommendationCounts = {
    high:
      (accessibilitySummary.missingNames > 0 ? 1 : 0) +
      (accessibilitySummary.invalidAriaStates > 0 ? 1 : 0) +
      (accessibilitySummary.customInteractiveWithoutTabindex > 0 ? 1 : 0),
    medium:
      (accessibilitySummary.keyboardActivationReview > 0 ? 1 : 0) +
      (accessibilitySummary.keyboardNavigationReview > 0 ? 1 : 0),
    review:
      (accessibilitySummary.positiveTabindex > 0 ? 1 : 0) +
      (accessibilitySummary.invalidTabindex > 0 ? 1 : 0),
  };

  const totalActiveRecommendations =
    priorityRecommendationCounts.high +
    priorityRecommendationCounts.medium +
    priorityRecommendationCounts.review;

  function formatColumnLabel(column) {
    const labels = {
      accessible_name: "Accessible Name",
      aria_expanded: "ARIA Expanded",
      aria_checked: "ARIA Checked",
      aria_selected: "ARIA Selected",
      aria_invalid: "ARIA Invalid",
      aria_pressed: "ARIA Pressed",
      aria_hidden: "ARIA Hidden",
      aria_required: "ARIA Required",
      aria_disabled: "ARIA Disabled",
      aria_readonly: "ARIA Readonly",
      has_accessible_name: "Has Accessible Name",
      suggested_scenarios: "Suggested QA Scenarios",
      data_testid: "Data Test ID",
      element_category: "Element Category",
      tabindex: "Tab Index",
      tabindex_attribute: "Tab Index Attribute",
    };

    return labels[column] ||
      column.replace(/_/g, " ").replace(/\b\w/g, char => char.toUpperCase());
  }

  function formatValue(value) {
    if (value === null || value === undefined) return "-";
    if (typeof value === "object") return JSON.stringify(value);
    return String(value);
  }

  return (
    <section className="dom-discovery-page">
      <div className="dom-discovery-header">
        <div>
          <h2>DOM Discovery</h2>
          <p>
            Discover visible interactive elements in your authorized
            application without interacting with them.
          </p>
        </div>
      </div>

      <div className="dom-discovery-card">
        <h3>Discovery Configuration</h3>

        <p>
          <strong>Selected Project ID:</strong>{" "}
          {projectId || "No project selected"}
        </p>

        <label htmlFor="dom-timeout">Discovery timeout</label>

        <select
          id="dom-timeout"
          value={timeoutMs}
          onChange={(event) => setTimeoutMs(Number(event.target.value))}
          disabled={loading}
        >
          <option value={10000}>10 seconds</option>
          <option value={20000}>20 seconds</option>
          <option value={30000}>30 seconds</option>
        </select>

        <button
          type="button"
          onClick={handleDiscovery}
          disabled={!projectId || loading}
        >
          {loading ? "Discovering DOM..." : "Run DOM Discovery"}
        </button>

        {loading && (
          <p className="dom-discovery-loading">
            Inspecting the authorized application. Please wait...
          </p>
        )}

        {error && (
          <div className="dom-discovery-error" role="alert">
            {error}
          </div>
        )}
      </div>

      {result && (
        <div className="dom-discovery-results">
          <h3>Discovery Results</h3>

          <div className="dom-discovery-stats">
            <div>
              <strong>{result.total_discovered ?? 0}</strong>
              <span>Discovered</span>
            </div>
            <div>
              <strong>{result.verified_count ?? 0}</strong>
              <span>Verified</span>
            </div>
            <div>
              <strong>{result.unresolved_count ?? 0}</strong>
              <span>Unresolved</span>
            </div>
            <div>
              <strong>{result.duration_ms ?? 0} ms</strong>
              <span>Duration</span>
            </div>
          </div>

          <h4>Accessibility Overview</h4>

          <div className="dom-discovery-stats">
            <div>
              <strong>{accessibilitySummary.named}</strong>
              <span>Accessible Names</span>
            </div>
            <div>
              <strong>{accessibilitySummary.missingNames}</strong>
              <span>Missing Names</span>
            </div>
            <div>
              <strong>{accessibilitySummary.ariaStates}</strong>
              <span>Elements with ARIA States</span>
            </div>
            <div>
              <strong>{accessibilitySummary.invalidAriaStates}</strong>
              <span>Invalid ARIA States</span>
            </div>
          </div>

          <h4>Keyboard Accessibility Overview</h4>

          <div className="dom-discovery-stats">
            <div>
              <strong>{accessibilitySummary.keyboardTabbable}</strong>
              <span>Tabbable Elements</span>
            </div>
            <div>
              <strong>{accessibilitySummary.programmaticFocusOnly}</strong>
              <span>Programmatic Focus Only</span>
            </div>
            <div>
              <strong>{accessibilitySummary.positiveTabindex}</strong>
              <span>Positive Tab Index</span>
            </div>
            <div>
              <strong>{accessibilitySummary.invalidTabindex}</strong>
              <span>Invalid Tab Index</span>
            </div>
            <div>
              <strong>{accessibilitySummary.customInteractiveWithoutTabindex}</strong>
              <span>Custom Interactive Without Tab Index</span>
            </div>
          </div>

          <h4>Keyboard Interaction Review</h4>

          <div className="dom-discovery-stats">
            <div>
              <strong>{accessibilitySummary.keyboardActivationReview}</strong>
              <span>Keyboard Activation Review</span>
            </div>
            <div>
              <strong>{accessibilitySummary.keyboardNavigationReview}</strong>
              <span>Keyboard Navigation Review</span>
            </div>
          </div>

          <h4>Missing Accessible Name Findings</h4>

          <div className="dom-discovery-findings">
            <p>
              <strong>{missingAccessibleNameElements.length}</strong>
              {" "}interactive elements require accessible-name review.
            </p>

            {missingAccessibleNameElements.length === 0 ? (
              <p>No missing accessible names were identified in classified interactive elements.</p>
            ) : (
              <ul>
                {missingAccessibleNameElements.map((element, index) => (
                  <li key={`${element.tag || "element"}-${element.role || "no-role"}-${index}`}>
                    <strong>Element:</strong> {element.tag || "-"}
                    {" | "}
                    <strong>Role:</strong> {element.role || "-"}
                    {" | "}
                    <strong>Category:</strong> {element.element_category || "-"}
                    {" | "}
                    <strong>Accessible Name:</strong> Missing
                  </li>
                ))}
              </ul>
            )}
          </div>

          <h4>Invalid ARIA State Findings</h4>

          <div className="dom-discovery-findings">
            <p>
              <strong>{invalidAriaStateElements.length}</strong>
              {" "}elements contain invalid ARIA state values.
            </p>

            {invalidAriaAttributeSummary.length > 0 && (
              <div>
                <strong>Invalid ARIA Attributes Summary</strong>
                <ul>
                  {invalidAriaAttributeSummary.map((item) => (
                    <li key={item.attribute}>
                      <strong>{formatColumnLabel(item.attribute)}:</strong>
                      {" "}{item.count} invalid occurrence(s)
                      {" | "}
                      {item.affected_elements} affected element(s)
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {invalidAriaStateElements.length === 0 ? (
              <p>No invalid ARIA state values were identified.</p>
            ) : (
              <ul>
                {invalidAriaStateElements.map((element, index) => (
                  <li key={`${element.tag || "element"}-${element.role || "no-role"}-aria-${index}`}>
                    <strong>Element:</strong> {element.tag || "-"}
                    {" | "}
                    <strong>Role:</strong> {element.role || "-"}
                    {" | "}
                    <strong>Category:</strong> {element.element_category || "-"}
                    <ul>
                      {element.invalid_aria_states.map((state) => (
                        <li key={state.attribute}>
                          <strong>Attribute:</strong> {formatColumnLabel(state.attribute)}
                          {" | "}
                          <strong>Current Value:</strong> {String(state.value)}
                          {" | "}
                          <strong>Allowed Values:</strong> {state.allowed_values.join(", ")}
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <h4>Accessibility Recommendations</h4>

          <div className="dom-discovery-priority-summary">
            <span>
              Total Active Recommendations: {totalActiveRecommendations}
            </span>
            <span>
              High ({priorityRecommendationCounts.high}): Accessibility and focus risks
            </span>
            <span>
              Medium ({priorityRecommendationCounts.medium}): Keyboard interaction review
            </span>
            <span>
              Review ({priorityRecommendationCounts.review}): Tab order and tabindex
            </span>
          </div>

          <ul className="dom-discovery-recommendations">
            {accessibilitySummary.missingNames > 0 && (
              <li>
                <span className="dom-discovery-priority-label dom-discovery-priority-high">HIGH</span> Provide meaningful accessible names for interactive elements that are missing them.
              </li>
            )}
            {accessibilitySummary.invalidAriaStates > 0 && (
              <li>
                <span className="dom-discovery-priority-label dom-discovery-priority-high">HIGH</span> Correct invalid ARIA state values according to supported ARIA attribute rules.
              </li>
            )}
            {accessibilitySummary.positiveTabindex > 0 && (
              <li>
                <span className="dom-discovery-priority-label dom-discovery-priority-review">REVIEW</span> Review positive tabindex values and prefer the natural DOM focus order.
              </li>
            )}
            {accessibilitySummary.invalidTabindex > 0 && (
              <li>
                <span className="dom-discovery-priority-label dom-discovery-priority-review">REVIEW</span> Correct invalid tabindex attribute values to valid integers.
              </li>
            )}
            {accessibilitySummary.customInteractiveWithoutTabindex > 0 && (
              <li>
                <span className="dom-discovery-priority-label dom-discovery-priority-high">HIGH</span> Review focusability of custom interactive elements without tabindex.
              </li>
            )}
            {accessibilitySummary.keyboardActivationReview > 0 && (
              <li>
                <span className="dom-discovery-priority-label dom-discovery-priority-medium">MEDIUM</span> Review keyboard activation behavior for custom interactive controls.
              </li>
            )}
            {accessibilitySummary.keyboardNavigationReview > 0 && (
              <li>
                <span className="dom-discovery-priority-label dom-discovery-priority-medium">MEDIUM</span> Review expected arrow-key navigation for custom interactive controls.
              </li>
            )}
            {accessibilitySummary.missingNames === 0 &&
              accessibilitySummary.invalidAriaStates === 0 &&
              accessibilitySummary.positiveTabindex === 0 &&
              accessibilitySummary.invalidTabindex === 0 &&
              accessibilitySummary.customInteractiveWithoutTabindex === 0 &&
              accessibilitySummary.keyboardActivationReview === 0 &&
              accessibilitySummary.keyboardNavigationReview === 0 && (
                <li>
                  No accessibility review items were identified by the current checks.
                </li>
              )}
          </ul>

          <p>
            <strong>Page:</strong> {result.page_title || result.page_url || "-"}
          </p>

          {elements.length === 0 ? (
            <p>No DOM elements were discovered.</p>
          ) : (
            <div className="dom-discovery-table-wrapper">
              <table className="dom-discovery-table">
                <thead>
                  <tr>
                    {columns.map((column) => (
                      <th key={column}>{formatColumnLabel(column)}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {elements.map((element, index) => (
                    <tr key={index}>
                      {columns.map((column) => (
                        <td key={column}>
                          {formatValue(element[column])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

export default DOMDiscovery;












































