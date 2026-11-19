
import React, { useState } from "react";

import "./APIAutomation.css";

const API_URL = "http://127.0.0.1:8000";

const DEFAULT_HEADERS = JSON.stringify(
  { "Content-Type": "application/json" },
  null,
  2
);

const DEFAULT_ASSERTIONS = JSON.stringify(
  [
    {
      "type": "status_code",
      "expected": 200
    }
  ],
  null,
  2
);

function APIAutomation() {
  const [project, setProject] = useState("Unified QA Platform");
  const [environment, setEnvironment] = useState("QA");
  const [method, setMethod] = useState("GET");
  const [url, setUrl] = useState("");
  const [testId, setTestId] = useState("API-TEST-001");
  const [testName, setTestName] = useState("Verify API response");
  const [headers, setHeaders] = useState(DEFAULT_HEADERS);
  const [auth, setAuth] = useState(
  JSON.stringify({ type: "none" }, null, 2)
    );
  const [jsonBody, setJsonBody] = useState("");
  const [timeout, setTimeout] = useState("15");
  const [assertions, setAssertions] = useState(DEFAULT_ASSERTIONS);
  const [rtmKey, setRtmKey] = useState("");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  const executeTest = async () => {
    setError("");
    setResult(null);

    if (!project.trim()) {
      setError("Please enter a project name.");
      return;
    }

    if (!url.trim()) {
      setError("Please enter the API URL.");
      return;
    }

    let parsedHeaders;
    let parsedAuth;
    let parsedAssertions;
    let parsedBody = null;

    try {
      parsedHeaders = JSON.parse(headers || "{}");
      parsedAuth = JSON.parse(auth || "{}");
      parsedAssertions = JSON.parse(assertions || "[]");

      if (
        !parsedHeaders ||
        typeof parsedHeaders !== "object" ||
        Array.isArray(parsedHeaders)
      ) {
        throw new Error("Headers must be a JSON object.");
      }

      if (
        !parsedAuth ||
        typeof parsedAuth !== "object" ||
        Array.isArray(parsedAuth)
      ) {
        throw new Error("Authentication must be a JSON object.");
      }

      if (!Array.isArray(parsedAssertions)) {
        throw new Error("Assertions must be a JSON array.");
      }

      if (jsonBody.trim()) {
        parsedBody = JSON.parse(jsonBody);
      }
    } catch (err) {
      setError(`Invalid configuration: ${err.message}`);
      return;
    }

    const payload = {
      project: project.trim(),
      environment,
      test_id: testId.trim() || "API-TEST-001",
      name: testName.trim() || "API Automation Test",
      method,
      url: url.trim(),
      headers: parsedHeaders,
      auth: parsedAuth,
      timeout_seconds: Number(timeout),
      assertions: parsedAssertions
    };

    if (parsedBody !== null) {
      payload.json_body = parsedBody;
    }

    if (rtmKey.trim()) {
      payload.rtm_test_case_key = rtmKey.trim();
    }

    setLoading(true);

    try {
      const response = await fetch(
        `${API_URL}/api/api-automation/execute`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify(payload)
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail
            ? typeof data.detail === "string"
              ? data.detail
              : JSON.stringify(data.detail)
            : "API execution failed."
        );
      }

      setResult(data);
    } catch (err) {
      setError(err.message || "Unable to execute API test.");
    } finally {
      setLoading(false);
    }
  };

  const execution = result?.execution;
  console.log("API EXECUTION RESULT:", result);
  const database = result?.database;
  let formattedResponseBody = execution?.response_body;

    if (typeof formattedResponseBody === "string") {
    try {
        formattedResponseBody = JSON.stringify(
        JSON.parse(formattedResponseBody),
        null,
        2
        );
    } catch {
        // Keep the original response if it is not valid JSON.
    }
    }

  return (
    <div className="api-automation-page">

      <div className="api-automation-header">
        <div>
          <h2>API Automation</h2>
          <p>
            Build, execute and validate API requests.
            Execution results are saved to the QA platform.
          </p>
        </div>
      </div>

      <section className="api-config-card">
        <h3>Test Configuration</h3>

        <div className="api-form-grid">
          <label>
            Project
            <input
              value={project}
              onChange={(e) => setProject(e.target.value)}
              placeholder="Project name"
            />
          </label>

          <label>
            Environment
            <select
              value={environment}
              onChange={(e) => setEnvironment(e.target.value)}
            >
              <option value="QA">QA</option>
              <option value="DEV">DEV</option>
              <option value="UAT">UAT</option>
              <option value="STAGING">STAGING</option>
              <option value="PRODUCTION">PRODUCTION</option>
            </select>
          </label>

          <label>
            Test ID
            <input
              value={testId}
              onChange={(e) => setTestId(e.target.value)}
            />
          </label>

          <label>
            Test Name
            <input
              value={testName}
              onChange={(e) => setTestName(e.target.value)}
            />
          </label>
        </div>
      </section>

      <section className="api-config-card">
        <h3>Request Builder</h3>

        <div className="api-request-row">
          <select
            className="api-method-select"
            value={method}
            onChange={(e) => setMethod(e.target.value)}
          >
            {["GET", "POST", "PUT", "PATCH", "DELETE"].map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>

          <input
            className="api-url-input"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://public-api.example.com/users/1"
          />

          <button
            type="button"
            className="api-execute-button"
            onClick={executeTest}
            disabled={loading}
          >
            {loading ? "Executing..." : "Execute"}
          </button>
        </div>

        <div className="api-form-grid api-editor-grid">
          <label>
            Headers (JSON)
            <textarea
              rows={7}
              value={headers}
              onChange={(e) => setHeaders(e.target.value)}
              spellCheck={false}
            />
          </label>

          <label>
            Authentication (JSON)
            <textarea
              rows={7}
              value={auth}
              onChange={(e) => setAuth(e.target.value)}
              placeholder={'{"type":"bearer","token":"YOUR_TOKEN"}'}
              spellCheck={false}
            />
          </label>

          <label>
            JSON Request Body
            <textarea
              rows={9}
              value={jsonBody}
              onChange={(e) => setJsonBody(e.target.value)}
              placeholder={'{\n  "name": "Test User"\n}'}
              spellCheck={false}
            />
          </label>

          <label>
            Assertions (JSON array)
            <textarea
              rows={9}
              value={assertions}
              onChange={(e) => setAssertions(e.target.value)}
              spellCheck={false}
            />
          </label>
        </div>

        <div className="api-form-grid api-bottom-fields">
          <label>
            Timeout (seconds)
            <input
              type="number"
              min="1"
              max="120"
              value={timeout}
              onChange={(e) => setTimeout(e.target.value)}
            />
          </label>

          <label>
            RTM Test Case Key (optional)
            <input
              value={rtmKey}
              onChange={(e) => setRtmKey(e.target.value)}
              placeholder="TC-001"
            />
          </label>
        </div>

        <p className="api-helper-text">
          Authentication and assertions must be valid JSON.
          Use only authorized API endpoints. The backend blocks
          non-public targets.
        </p>
      </section>

      {error && (
        <section className="api-error-card">
          <strong>Execution Error</strong>
          <p>{error}</p>
        </section>
      )}

      {execution && (
        <>
          <section className="api-result-card">
            <div className="api-result-heading">
              <h3>Execution Result</h3>

              <span
                className={`api-status-badge ${
                  execution.status === "passed"
                    ? "api-status-passed"
                    : "api-status-failed"
                }`}
              >
                {(execution.status || "unknown").toUpperCase()}
              </span>
            </div>

            <div className="api-result-grid">
              <div>
                <span>Test ID</span>
                <strong>{execution.test_id}</strong>
              </div>

              <div>
                <span>Test Name</span>
                <strong>{execution.name}</strong>
              </div>

              <div>
                <span>Duration</span>
                <strong>{execution.duration_ms} ms</strong>
              </div>

              <div>
                <span>Failure Category</span>
                <strong>{execution.failure_category || "None"}</strong>
              </div>
            </div>

            {execution.error_message && (
              <div className="api-error-detail">
                <strong>Error Message</strong>
                <pre>{execution.error_message}</pre>
              </div>
            )}

            {execution.stack_trace && (
              <details className="api-details">
                <summary>View Stack Trace</summary>
                <pre>{execution.stack_trace}</pre>
              </details>
            )}

            <div className="api-response-section">

                <h4>HTTP Response</h4>

                <div className="api-http-summary">
                    <div>
                    <span>HTTP Status Code</span>
                    <strong
                        className={
                        execution.response_status_code >= 200 &&
                        execution.response_status_code < 300
                            ? "api-text-success"
                            : "api-text-danger"
                        }
                    >
                        {execution.response_status_code ?? "N/A"}
                    </strong>
                    </div>

                    <div>
                    <span>Response Time</span>
                    <strong>
                        {execution.response_time_ms != null
                        ? `${execution.response_time_ms} ms`
                        : "N/A"}
                    </strong>
                    </div>

                    <div>
                    <span>Request Method</span>
                    <strong>{execution.request_method || "N/A"}</strong>
                    </div>
                </div>

                <div className="api-request-url">
                    <strong>Request URL</strong>
                    <code>{execution.request_url || "N/A"}</code>
                </div>

                
                <div className="api-assertions-section">
                    <h4>Assertion Results</h4>

                    {Array.isArray(execution.assertions) &&
                    execution.assertions.length > 0 ? (
                        <div className="api-assertion-list">
                            {execution.assertions.map((assertion, index) => (
                                <div
                                    className="api-assertion-item"
                                    key={`${assertion.type}-${index}`}
                                >
                                    <div className="api-assertion-content">
                                        <strong>
                                            {assertion.description ||
                                                assertion.type?.replaceAll("_", " ").toUpperCase()}
                                        </strong>

                                        {assertion.operator && (
                                            <p>
                                                <strong>Operator:</strong>{" "}
                                                {assertion.operator}
                                            </p>
                                        )}

                                        <div className="api-assertion-values">
                                            <div>
                                                <span>Expected</span>
                                                <code>
                                                    {assertion.expected !== undefined &&
                                                    assertion.expected !== null
                                                        ? JSON.stringify(assertion.expected)
                                                        : "N/A"}
                                                </code>
                                            </div>

                                            <div>
                                                <span>Actual</span>
                                                <code>
                                                    {assertion.actual !== undefined &&
                                                    assertion.actual !== null
                                                        ? JSON.stringify(assertion.actual)
                                                        : "N/A"}
                                                </code>
                                            </div>
                                        </div>

                                        <p className="api-assertion-message">
                                            {assertion.message ||
                                                "No assertion details available."}
                                        </p>
                                    </div>

                                    <span
                                        className={`api-assertion-badge ${
                                            assertion.passed
                                                ? "api-assertion-passed"
                                                : "api-assertion-failed"
                                        }`}
                                    >
                                        {assertion.passed ? "PASSED" : "FAILED"}
                                    </span>
                                </div>
                            ))}
                        </div>
                    ) : (
                        <p>No assertion results available.</p>
                    )}
                </div>


                <div className="api-response-body-section">
                    <div className="api-response-body-heading">
                    <h4>Response Body</h4>

                    <span>
                        {execution.response_body_truncated
                        ? "Response truncated"
                        : "Complete response"}
                    </span>
                    </div>

                    <pre className="api-response-body">
                    {formattedResponseBody != null
                        ? formattedResponseBody
                        : "No response body available."}
                    </pre>
                </div>

                </div>
          </section>

          {database && (
            <section className="api-result-card">
              <h3>Database Ingestion</h3>

              <p>{database.message}</p>

              <div className="api-result-grid">
                <div>
                  <span>Run ID</span>
                  <strong>{database.run_id}</strong>
                </div>

                <div>
                  <span>Framework</span>
                  <strong>{database.framework}</strong>
                </div>

                <div>
                  <span>Total Tests</span>
                  <strong>{database.total_tests}</strong>
                </div>
              </div>
            </section>
          )}
        </>
      )}

    </div>
  );
}

export default APIAutomation;
