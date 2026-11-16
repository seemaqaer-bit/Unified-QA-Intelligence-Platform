
import { useEffect, useMemo, useState } from "react";
import "./Reports.css";

const API_URL = "http://127.0.0.1:8010";

function formatDate(value) {
  if (!value) return "—";

  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString();
}

function formatDuration(value) {
  if (value === null || value === undefined) return "—";

  return value >= 1000
    ? `${(value / 1000).toFixed(2)} s`
    : `${value} ms`;
}

function getErrorMessage(data, fallback) {
  if (typeof data?.detail === "string") return data.detail;
  if (data?.detail) return JSON.stringify(data.detail);
  return fallback;
}

async function fetchJson(url) {
  const response = await fetch(url);
  const data = await response.json();

  if (!response.ok) {
    throw new Error(getErrorMessage(data, "Request failed."));
  }

  return data;
}

function downloadCsv(filename, headers, rows) {
  const escapeCell = (value) => {
    let cell =
      value === null || value === undefined
        ? ""
        : String(value);

    // Prevent spreadsheet formula injection.
    if (/^[\s]*[=+\-@]/.test(cell)) {
      cell = `'${cell}`;
    }

    return `"${cell.replace(/"/g, '""')}"`;
  };

  const csv = [headers, ...rows]
    .map((row) => row.map(escapeCell).join(","))
    .join("\r\n");

  const blob = new Blob(
    ["\uFEFF", csv],
    { type: "text/csv;charset=utf-8;" }
  );

  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");

  link.href = url;
  link.download = filename;

  document.body.appendChild(link);
  link.click();
  link.remove();

  window.setTimeout(() => {
    window.URL.revokeObjectURL(url);
  }, 1000);
}

function Reports({
  projectId: globalProjectId,
  onProjectChange,
}) {
  const [projectId, setProjectId] = useState(globalProjectId || "2");
  const [loadedProjectId, setLoadedProjectId] = useState(globalProjectId || "2");

  const [history, setHistory] = useState([]);
  const [totalExecutions, setTotalExecutions] = useState(0);
  const [projectName, setProjectName] = useState("");
  const [coverage, setCoverage] = useState(null);
  const [healthReport, setHealthReport] = useState(null);
  const [healthExportMessage, setHealthExportMessage] = useState("");
  const [pdfExportLoading, setPdfExportLoading] = useState(false);
  const [pdfExportMessage, setPdfExportMessage] = useState("");

  const [analytics, setAnalytics] = useState(null);
  const [hotspots, setHotspots] = useState([]);
  const [periodDays, setPeriodDays] = useState("30");

  const [selectedExecutionId, setSelectedExecutionId] = useState(null);
  const [executionDetails, setExecutionDetails] = useState(null);

  const [statusFilter, setStatusFilter] = useState("all");

  const [loading, setLoading] = useState(false);
  const [analyticsLoading, setAnalyticsLoading] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [exportLoading, setExportLoading] = useState(false);
  const [coverageExportMessage, setCoverageExportMessage] = useState("");

  const [error, setError] = useState("");
  const [analyticsError, setAnalyticsError] = useState("");
  const [detailError, setDetailError] = useState("");
  const [exportMessage, setExportMessage] = useState("");

  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
  if (!globalProjectId) return;

  const normalizedId = String(globalProjectId);

  setProjectId(normalizedId);
  setStatusFilter("all");
  setLoadedProjectId(normalizedId);
  if (onProjectChange) {
  onProjectChange(normalizedId);
  }
  }, [globalProjectId]);
  // --------------------------------------------
  // Load execution history
  // --------------------------------------------

  useEffect(() => {
    let cancelled = false;

    async function loadHistory() {
      setLoading(true);
      setError("");
      setExecutionDetails(null);
      setSelectedExecutionId(null);

      try {
        const data = await fetchJson(
          `${API_URL}/api/projects/${encodeURIComponent(
            loadedProjectId
          )}/executions/?limit=100&offset=0`
        );

        if (!cancelled) {
          setHistory(data.executions || []);
          setTotalExecutions(data.total_executions || 0);
          setProjectName(data.project_name || "");
        }
      } catch (err) {
        if (!cancelled) {
          setHistory([]);
          setTotalExecutions(0);
          setProjectName("");
          setError(err.message || "Unable to load execution history.");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    loadHistory();

    return () => {
      cancelled = true;
    };
  }, [loadedProjectId, refreshKey]);

  // --------------------------------------------
  // Load execution analytics and failure hotspots
  // --------------------------------------------

  useEffect(() => {
    let cancelled = false;

    async function loadAnalytics() {
      setAnalyticsLoading(true);
      setAnalyticsError("");
      setAnalytics(null);
      setCoverage(null);
      setHotspots([]);
      setHealthReport(null);

      try {
        const projectPath = `${API_URL}/api/projects/${encodeURIComponent(
          loadedProjectId
        )}/analytics`;

       const [overview, hotspotData, coverageData, healthData] =
            await Promise.all([
                fetchJson(
                `${projectPath}/overview?days=${periodDays}`
                ),
                fetchJson(
                `${projectPath}/failure-hotspots?days=${periodDays}&limit=10`
                ),
                fetchJson(
                `${projectPath}/requirement-coverage`
                ),
                fetchJson(
                `${projectPath}/health-report?days=${periodDays}`
                )
            ]);

            if (!cancelled) {
            setAnalytics(overview);
            setHotspots(hotspotData.failure_hotspots || []);
            setCoverage(coverageData);
            setHealthReport(healthData);
            }
      } catch (err) {
        if (!cancelled) {
          setAnalyticsError(
            err.message || "Unable to load execution analytics."
          );
        }
      } finally {
        if (!cancelled) setAnalyticsLoading(false);
      }
    }

    loadAnalytics();

    return () => {
      cancelled = true;
    };
  }, [loadedProjectId, periodDays, refreshKey]);

  // --------------------------------------------
  // Load individual execution details
  // --------------------------------------------

  async function openExecution(executionId) {
    setSelectedExecutionId(executionId);
    setExecutionDetails(null);
    setDetailError("");
    setDetailLoading(true);

    try {
      const data = await fetchJson(
        `${API_URL}/api/projects/${encodeURIComponent(
          loadedProjectId
        )}/executions/${executionId}`
      );

      setExecutionDetails(data);
    } catch (err) {
      setDetailError(
        err.message || "Unable to load execution details."
      );
    } finally {
      setDetailLoading(false);
    }
  }

  // --------------------------------------------
  // Export all execution history to CSV
  // --------------------------------------------

  async function exportExecutionHistory() {
    setExportLoading(true);
    setExportMessage("");

    try {
      const allExecutions = [];
      let offset = 0;
      let total = null;

      while (
        total === null ||
        allExecutions.length < total
      ) {
        const data = await fetchJson(
          `${API_URL}/api/projects/${encodeURIComponent(
            loadedProjectId
          )}/executions/?limit=100&offset=${offset}`
        );

        total = data.total_executions || 0;

        const page = data.executions || [];

        if (page.length === 0) break;

        allExecutions.push(...page);
        offset += page.length;
      }

      if (allExecutions.length === 0) {
        setExportMessage(
          "No execution records available to export."
        );
        return;
      }

      const headers = [
        "Execution ID",
        "Execution Name",
        "Application URL",
        "Status",
        "Started At",
        "Completed At",
        "Total Test Cases",
        "Passed",
        "Failed",
        "Timed Out",
        "Errors",
        "Skipped"
      ];

      const rows = allExecutions.map((item) => [
        item.execution_id,
        item.execution_name,
        item.application_url,
        item.status,
        item.started_at,
        item.completed_at,
        item.total_test_cases,
        item.passed_count,
        item.failed_count,
        item.timed_out_count,
        item.error_count,
        item.skipped_count
      ]);

      downloadCsv(
        `execution-history-project-${loadedProjectId}.csv`,
        headers,
        rows
      );

      setExportMessage(
        `Successfully exported ${allExecutions.length} execution records.`
      );

    } catch (err) {
      setExportMessage(
        err.message || "Unable to export execution history."
      );
    } finally {
      setExportLoading(false);
    }
  }

  async function exportRequirementCoverage() {
  setCoverageExportMessage("");

  try {
    if (!coverage?.requirements?.length) {
      setCoverageExportMessage("No requirement coverage data available.");
      return;
    }

    const headers = [
      "Project ID",
      "Project Name",
      "Requirement Key",
      "Requirement Title",
      "Requirement Status",
      "Total Criteria",
      "Linked Criteria",
      "Approved Covered Criteria",
      "Uncovered Criteria",
      "Linked Coverage %",
      "Approved Coverage %",
      "Criterion Key",
      "Criterion Description",
      "Linked Test Cases",
      "Approved Test Cases",
      "Pending Test Cases",
      "Rejected Test Cases",
      "Coverage Status"
    ];

    const rows = [];

    coverage.requirements.forEach((requirement) => {
      requirement.criteria.forEach((criterion) => {
        rows.push([
          coverage.project_id,
          coverage.project_name,
          requirement.requirement_key,
          requirement.title,
          requirement.review_status,
          requirement.total_criteria,
          requirement.linked_criteria,
          requirement.approved_covered_criteria,
          requirement.uncovered_criteria,
          requirement.linked_coverage_percent,
          requirement.approved_coverage_percent,
          criterion.criterion_key,
          criterion.description,
          criterion.linked_test_cases,
          criterion.approved_test_cases,
          criterion.pending_test_cases,
          criterion.rejected_test_cases,
          criterion.coverage_status
        ]);
      });
    });

    downloadCsv(
      `requirement-coverage-project-${loadedProjectId}.csv`,
      headers,
      rows
    );

    setCoverageExportMessage(
      `Successfully exported ${rows.length} acceptance criteria.`
    );

  } catch (err) {
    setCoverageExportMessage(
      err.message || "Unable to export requirement coverage."
    );
  }
    }

function exportHealthReport() {
  setHealthExportMessage("");

  if (!healthReport) {
    setHealthExportMessage("Health report data is unavailable.");
    return;
  }

  const headers = [
    "Section",
    "Metric",
    "Value",
    "Unit",
    "Status",
    "Details"
  ];

  const rows = [];

  const addRow = (
    section,
    metric,
    value,
    unit = "",
    status = "",
    details = ""
  ) => {
    rows.push([
      section,
      metric,
      value ?? "Not available",
      unit,
      status,
      details
    ]);
  };

  addRow(
    "Project",
    "Project name",
    healthReport.project_name
  );

  addRow(
    "Project",
    "Overall health",
    healthReport.overall_status
  );

  addRow(
    "Project",
    "Environment",
    healthReport.environment
  );

  addRow(
    "Report",
    "Generated at",
    healthReport.generated_at
  );

  addRow(
    "Report",
    "Period",
    healthReport.report_period_days,
    "days"
  );

  Object.entries(healthReport.requirement_coverage).forEach(
    ([key, value]) => {
      if (typeof value === "number") {
        addRow("Requirement Coverage", key, value);
      }
    }
  );

  Object.entries(healthReport.test_case_review).forEach(
    ([key, value]) => {
      addRow("Test Case Review", key, value);
    }
  );

  Object.entries(healthReport.execution_analytics).forEach(
    ([key, value]) => {
      addRow("Execution Analytics", key, value);
    }
  );

  healthReport.health_indicators.forEach((item) => {
    addRow(
      "Health Indicator",
      item.name,
      item.value,
      item.unit,
      item.status,
      item.description
    );
  });

  healthReport.failure_hotspots.forEach((item) => {
    addRow(
      "Failure Hotspot",
      `TC-${item.test_case_id}: ${item.test_case_title}`,
      item.failure_count,
      "failures",
      "needs_attention",
      `Failed: ${item.failed_count}; Timed out: ${item.timed_out_count}; Errors: ${item.error_count}`
    );
  });

  downloadCsv(
    `qa-health-report-project-${loadedProjectId}.csv`,
    headers,
    rows
  );

  setHealthExportMessage(
    "QA Health Report CSV exported successfully."
  );
    }

async function exportHealthReportPdf() {
  setPdfExportLoading(true);
  setPdfExportMessage("");

  try {
    const response = await fetch(
      `${API_URL}/api/projects/${encodeURIComponent(
        loadedProjectId
      )}/analytics/health-report/pdf?days=${periodDays}`
    );

    if (!response.ok) {
      let message = "Unable to generate PDF report.";

      try {
        const data = await response.json();
        message = getErrorMessage(data, message);
      } catch {
        // Keep the fallback message for non-JSON errors.
      }

      throw new Error(message);
    }

    const contentType = response.headers.get("content-type") || "";

    if (!contentType.includes("application/pdf")) {
      throw new Error("The server did not return a PDF document.");
    }

    const blob = await response.blob();

    if (blob.size === 0) {
      throw new Error("The generated PDF is empty.");
    }

    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = `qa-health-report-project-${loadedProjectId}.pdf`;

    document.body.appendChild(link);
    link.click();
    link.remove();

    window.URL.revokeObjectURL(url);

    setPdfExportMessage("QA Health PDF downloaded successfully.");

  } catch (err) {
    setPdfExportMessage(
      err.message || "Unable to download the PDF report."
    );
  } finally {
    setPdfExportLoading(false);
  }
}

  // --------------------------------------------
  // Derived values
  // --------------------------------------------

  const filteredHistory = useMemo(() => {
    if (statusFilter === "all") return history;

    return history.filter(
      (execution) => execution.status === statusFilter
    );
  }, [history, statusFilter]);

  const summary = analytics?.summary || {};

  // --------------------------------------------
  // Project selection
  // --------------------------------------------

  function handleProjectSubmit(event) {
    event.preventDefault();

    const normalizedId = projectId.trim();

    if (!/^[1-9]\d*$/.test(normalizedId)) {
      setError("Enter a valid positive project ID.");
      return;
    }

    setStatusFilter("all");
    setExportMessage("");
    setLoadedProjectId(normalizedId);
  }

  return (
    <section className="reports-page">

      {/* PAGE HEADER */}

      <div className="reports-heading">
        <div>
          <p className="reports-eyebrow">
            QUALITY ANALYTICS
          </p>

          <h2>Execution Reports</h2>

          <p className="reports-subtitle">
            Monitor test execution results and investigate failures.
          </p>
        </div>

        <form
          className="reports-project-form"
          onSubmit={handleProjectSubmit}
        >
          <label htmlFor="reports-project-id">
            Project ID
          </label>

          <input
            id="reports-project-id"
            type="number"
            min="1"
            value={projectId}
            onChange={(event) =>
              setProjectId(event.target.value)
            }
          />

          <button type="submit">
            Load Project
          </button>

          <button
            type="button"
            className="reports-refresh-button"
            onClick={() => setRefreshKey((value) => value + 1)}
            disabled={loading || analyticsLoading}
          >
            Refresh
          </button>
        </form>
      </div>

      {projectName && (
        <div className="reports-project-info">
          <span>Current project</span>

          <strong>{projectName}</strong>

          <span className="reports-project-id">
            ID: {loadedProjectId}
          </span>
        </div>
      )}

      {error && (
        <div className="reports-alert reports-error" role="alert">
          {error}
        </div>
      )}

      {/* EXECUTION SUMMARY */}

      <div className="reports-metrics">

        <article className="report-metric-card">
          <span>Total Executions</span>

          <strong>{totalExecutions}</strong>

          <small>All recorded project runs</small>
        </article>

        <article className="report-metric-card">
          <span>Passed Tests</span>

          <strong className="metric-success">
            {analyticsLoading ? "..." : summary.passed_count ?? 0}
          </strong>

          <small>Last {periodDays} days</small>
        </article>

        <article className="report-metric-card">
          <span>Failed Tests</span>

          <strong className="metric-danger">
            {analyticsLoading ? "..." : summary.failure_count ?? 0}
          </strong>

          <small>Failed, timed out or errored</small>
        </article>

        <article className="report-metric-card">
          <span>Success Rate</span>

          <strong>
            {analyticsLoading
              ? "..."
              : summary.success_rate === null ||
                summary.success_rate === undefined
                ? "—"
                : `${summary.success_rate}%`}
          </strong>

          <small>Last {periodDays} days</small>
        </article>

      </div>

      {/* EXECUTION TRENDS */}

      <section className="reports-section">

        <div className="reports-section-heading">
            <div>
                <h3>Requirement Coverage</h3>
                <p>
                Track acceptance-criteria coverage and QA review progress.
                </p>
            </div>

            <button
                type="button"
                className="reports-export-button"
                onClick={exportRequirementCoverage}
                disabled={!coverage?.requirements?.length}
            >
                ↓ Export Coverage CSV
            </button>
            </div>

            {coverageExportMessage && (
            <p className="reports-export-message" role="status">
                {coverageExportMessage}
            </p>
            )}

          <select
            aria-label="Analytics period"
            value={periodDays}
            onChange={(event) => setPeriodDays(event.target.value)}
          >
            <option value="7">Last 7 days</option>
            <option value="30">Last 30 days</option>
            <option value="90">Last 90 days</option>
            <option value="365">Last 365 days</option>
          </select>

        {analyticsError && (
          <div className="reports-alert reports-error" role="alert">
            {analyticsError}
          </div>
        )}

        {analyticsLoading ? (
          <div className="reports-empty">
            Loading execution trends...
          </div>
        ) : !analytics?.daily_trends?.length ? (
          <div className="reports-empty">
            <strong>No execution trends available</strong>
            <p>
              Daily trends will appear after test executions are recorded.
            </p>
          </div>
        ) : (
          <div className="reports-trend-list">

            {analytics.daily_trends.map((day) => {
              const testCount = Number(day.test_count) || 0;

              const passed = Number(day.passed_count) || 0;
              const failed = Number(day.failed_count) || 0;
              const timedOut = Number(day.timed_out_count) || 0;
              const errors = Number(day.error_count) || 0;

              const percentage = (value) =>
                testCount > 0
                  ? `${(value / testCount) * 100}%`
                  : "0%";

              return (
                <div
                  className="reports-trend-row"
                  key={day.execution_date}
                >
                  <span className="reports-trend-date">
                    {new Date(
                      `${day.execution_date}T00:00:00`
                    ).toLocaleDateString(undefined, {
                      month: "short",
                      day: "numeric"
                    })}
                  </span>

                  <div
                    className="reports-trend-track"
                    aria-label={`${passed} passed, ${failed} failed, ${timedOut} timed out, ${errors} errors`}
                  >
                    <span
                      className="trend-segment trend-passed"
                      style={{ width: percentage(passed) }}
                    />

                    <span
                      className="trend-segment trend-failed"
                      style={{ width: percentage(failed) }}
                    />

                    <span
                      className="trend-segment trend-timeout"
                      style={{ width: percentage(timedOut) }}
                    />

                    <span
                      className="trend-segment trend-error"
                      style={{ width: percentage(errors) }}
                    />
                  </div>

                  <span className="reports-trend-count">
                    {day.execution_count} runs
                  </span>

                  <small>
                    {passed}/{testCount} passed
                  </small>
                </div>
              );
            })}

          </div>
        )}

        <div className="reports-chart-legend">
          <span><i className="legend-passed" /> Passed</span>
          <span><i className="legend-failed" /> Failed</span>
          <span><i className="legend-timeout" /> Timed out</span>
          <span><i className="legend-error" /> Error</span>
        </div>

      </section>

      {/* FAILURE HOTSPOTS */}

      <section className="reports-section">

        <div className="reports-section-heading">
          <div>
            <h3>Failure Hotspots</h3>

            <p>
              Test cases with the most recorded failures.
            </p>
          </div>
        </div>

        {analyticsLoading ? (
          <div className="reports-empty">
            Loading failure analytics...
          </div>
        ) : hotspots.length === 0 ? (
          <div className="reports-empty">
            <strong>No failure hotspots found</strong>

            <p>
              Failed, timed-out and errored test cases will appear here.
            </p>
          </div>
        ) : (
          <div className="reports-table-wrapper">
            <table className="reports-table">
              <thead>
                <tr>
                  <th>Test Case</th>
                  <th>Total Failures</th>
                  <th>Failed</th>
                  <th>Timed Out</th>
                  <th>Errors</th>
                  <th>Last Failure</th>
                </tr>
              </thead>

              <tbody>
                {hotspots.map((item) => (
                  <tr key={item.test_case_id}>
                    <td>
                      <strong>{item.test_case_title}</strong>
                      <small>TC-{item.test_case_id}</small>
                    </td>

                    <td>
                      <strong className="metric-danger">
                        {item.failure_count}
                      </strong>
                    </td>

                    <td>{item.failed_count}</td>

                    <td>{item.timed_out_count}</td>

                    <td>{item.error_count}</td>

                    <td>{formatDate(item.last_failure_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

      </section>


      {/* REQUIREMENT COVERAGE */}

      <section className="reports-section">

        <div className="reports-section-heading">
          <div>
            <h3>Requirement Coverage</h3>
            <p>
              Track acceptance-criteria coverage and QA review progress.
            </p>
          </div>
        </div>

        {analyticsLoading ? (
          <div className="reports-empty">
            Loading requirement coverage...
          </div>
        ) : !coverage?.requirements?.length ? (
          <div className="reports-empty">
            <strong>No requirements available</strong>
            <p>
              Extracted requirements and acceptance criteria will
              appear here.
            </p>
          </div>
        ) : (
          <>
            <div className="reports-coverage-summary">

              <article className="coverage-metric-card">
                <span>Total Requirements</span>
                <strong>
                  {coverage.summary.total_requirements}
                </strong>
              </article>

              <article className="coverage-metric-card">
                <span>Total Criteria</span>
                <strong>
                  {coverage.summary.total_criteria}
                </strong>
              </article>

              <article className="coverage-metric-card">
                <span>Linked Coverage</span>
                <strong>
                  {coverage.summary.linked_coverage_percent ?? "—"}%
                </strong>
              </article>

              <article className="coverage-metric-card">
                <span>Approved Coverage</span>
                <strong className="coverage-warning">
                  {coverage.summary.approved_coverage_percent ?? "—"}%
                </strong>
              </article>

            </div>

            <div className="reports-coverage-review-summary">
              <span>
                Approved test cases:
                <strong>
                  {coverage.summary.approved_test_cases}
                </strong>
              </span>

              <span>
                Pending:
                <strong>
                  {coverage.summary.pending_test_cases}
                </strong>
              </span>

              <span>
                Rejected:
                <strong>
                  {coverage.summary.rejected_test_cases}
                </strong>
              </span>

              <span>
                Uncovered criteria:
                <strong>
                  {coverage.summary.uncovered_criteria}
                </strong>
              </span>
            </div>

            {coverage.requirements.map((requirement) => {

              const approvedPercent = Math.min(
                100,
                Math.max(
                  0,
                  Number(requirement.approved_coverage_percent) || 0
                )
              );

              return (
                <div
                  className="reports-requirement-card"
                  key={requirement.requirement_id}
                >

                  <div className="reports-requirement-heading">
                    <div>
                      <span className="reports-requirement-key">
                        {requirement.requirement_key}
                      </span>

                      <h4>{requirement.title}</h4>
                    </div>

                    <span
                      className={`report-status status-${requirement.review_status}`}
                    >
                      {requirement.review_status}
                    </span>
                  </div>

                  <div className="reports-coverage-progress-info">
                    <span>Approved criterion coverage</span>
                    <strong>{approvedPercent}%</strong>
                  </div>

                  <div
                    className="reports-coverage-progress"
                    role="progressbar"
                    aria-valuenow={approvedPercent}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-label={`Approved coverage for ${requirement.requirement_key}`}
                  >
                    <div
                      className="reports-coverage-progress-fill"
                      style={{ width: `${approvedPercent}%` }}
                    />
                  </div>

                  <div className="reports-coverage-table-wrapper">

                    <table className="reports-table">
                      <thead>
                        <tr>
                          <th>Acceptance Criterion</th>
                          <th>Linked</th>
                          <th>Approved</th>
                          <th>Pending</th>
                          <th>Rejected</th>
                          <th>Coverage</th>
                        </tr>
                      </thead>

                      <tbody>
                        {requirement.criteria.map((criterion) => (
                          <tr key={criterion.criterion_id}>
                            <td>
                              <strong>
                                {criterion.criterion_key}
                              </strong>

                              <small>
                                {criterion.description}
                              </small>
                            </td>

                            <td>{criterion.linked_test_cases}</td>
                            <td className="metric-success">
                              {criterion.approved_test_cases}
                            </td>
                            <td>{criterion.pending_test_cases}</td>
                            <td className="metric-danger">
                              {criterion.rejected_test_cases}
                            </td>

                            <td>
                              <span
                                className={`report-status coverage-${criterion.coverage_status}`}
                              >
                                {criterion.coverage_status === "needs_review"
                                  ? "Needs review"
                                  : criterion.coverage_status}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>

                  </div>

                </div>
              );
            })}

          </>
        )}

      </section>
    
      {/* CONSOLIDATED QA HEALTH REPORT */}

      <section className="reports-section reports-health-section">

        <div className="reports-section-heading">
          <div>
            <h3>Consolidated QA Health Report</h3>
            <p>
              Overall project quality across requirements,
              test reviews and execution.
            </p>
          </div>

          
            {healthReport && (
            <div className="reports-health-export-actions">
                <button
                type="button"
                className="reports-export-button"
                onClick={exportHealthReport}
                >
                Export QA Health CSV
                </button>

                <button
                type="button"
                className="reports-pdf-button"
                onClick={exportHealthReportPdf}
                disabled={pdfExportLoading}
                >
                {pdfExportLoading ? "Generating PDF..." : "Download PDF"}
                </button>
            </div>
            )}

        </div>
        
        {pdfExportMessage && (
            <p
                className="reports-export-message"
                role="status"
            >
                {pdfExportMessage}
            </p>
            )}

        {analyticsLoading ? (
          <div className="reports-empty">
            Generating consolidated QA Health Report...
          </div>
        ) : !healthReport ? (
          <div className="reports-empty">
            <strong>Health report unavailable</strong>
            <p>Check the backend analytics API.</p>
          </div>
        ) : (
          <>
            <div className="reports-health-overall">

              <div>
                <span>Overall Project Status</span>

                <strong>
                  {healthReport.overall_status
                    .replaceAll("_", " ")
                    .toUpperCase()}
                </strong>
              </div>

              <span className="reports-health-period">
                Last {healthReport.report_period_days} days
              </span>

            </div>

            <div className="reports-health-metrics">

              <article className="health-metric-card">
                <span>Approved Coverage</span>

                <strong className="coverage-warning">
                {healthReport.requirement_coverage
                    .approved_coverage_percent ?? "—"}%
                </strong>

                <small>
                  {healthReport.requirement_coverage
                    .approved_covered_criteria}
                  {" of "}
                  {healthReport.requirement_coverage.total_criteria}
                  {" criteria"}
                </small>
              </article>

              <article className="health-metric-card">
                <span>Test Case Approval</span>

                <strong>
                  {healthReport.test_case_review.approval_rate ?? "—"}%
                </strong>

                <small>
                  {healthReport.test_case_review.approved_test_cases}
                  {" approved test cases"}
                </small>
              </article>

              <article className="health-metric-card">
                <span>Total Executions</span>

                <strong>
                  {healthReport.execution_analytics.total_executions}
                </strong>

                <small>Recorded execution runs</small>
              </article>

              <article className="health-metric-card">
                <span>Execution Success</span>

                <strong>
                  {healthReport.execution_analytics.success_rate == null
                    ? "—"
                    : `${healthReport.execution_analytics.success_rate}%`}
                </strong>

                <small>
                  {healthReport.execution_analytics.total_test_results}
                  {" test results"}
                </small>
              </article>

            </div>

            <h4 className="reports-health-subheading">
              Quality Health Indicators
            </h4>

            <div className="reports-health-indicators">

              {healthReport.health_indicators.map((item) => (
                <article
                  className="reports-health-indicator"
                  key={item.name}
                >
                  <div>
                    <strong>{item.name}</strong>

                    <span className={`report-status health-indicator-${item.status}`}>
                      {item.status.replaceAll("_", " ")}
                    </span>
                  </div>

                  <strong className="health-indicator-value">
                    {item.value == null
                      ? "Not available"
                      : `${item.value}${item.unit}`}
                  </strong>

                  <p>{item.description}</p>
                </article>
              ))}

            </div>

            <div className="reports-health-generated">
              Report generated: {formatDate(healthReport.generated_at)}
            </div>
          </>
        )}

      </section>


      {/* EXECUTION HISTORY */}

      <section className="reports-section">

        <div className="reports-section-heading">
          <div>
            <h3>Execution History</h3>

            <p>
              Review previous test runs for this project.
              {totalExecutions > history.length &&
                ` Showing ${history.length} of ${totalExecutions} records.`}
            </p>
          </div>

          <div className="reports-history-actions">

            <select
              aria-label="Filter executions by status"
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
            >
              <option value="all">All statuses</option>
              <option value="running">Running</option>
              <option value="passed">Passed</option>
              <option value="failed">Failed</option>
              <option value="timed_out">Timed out</option>
              <option value="error">Error</option>
              <option value="skipped">Skipped</option>
            </select>

            <button
              type="button"
              className="reports-export-button"
              onClick={exportExecutionHistory}
              disabled={exportLoading || totalExecutions === 0}
            >
              {exportLoading ? "Exporting..." : "↓ Export CSV"}
            </button>

          </div>
        </div>

        {exportMessage && (
          <p className="reports-export-message" role="status">
            {exportMessage}
          </p>
        )}

        {loading ? (
          <div className="reports-empty">
            Loading execution history...
          </div>
        ) : filteredHistory.length === 0 ? (
          <div className="reports-empty">
            <strong>No execution records found</strong>

            <p>
              {statusFilter === "all"
                ? "Completed and in-progress executions will appear here."
                : `No executions with status "${statusFilter}" were found.`}
            </p>
          </div>
        ) : (
          <div className="reports-table-wrapper">
            <table className="reports-table">
              <thead>
                <tr>
                  <th>Execution</th>
                  <th>Date</th>
                  <th>Status</th>
                  <th>Engine / Source</th>
                  <th>Total Tests</th>
                  <th>Passed</th>
                  <th>Failed</th>
                  <th>Actions</th>
                </tr>
              </thead>

              <tbody>
                {filteredHistory.map((execution) => (
                  <tr
                    key={execution.execution_id}
                    className={
                      selectedExecutionId === execution.execution_id
                        ? "selected-report-row"
                        : ""
                    }
                  >
                    <td>
                      <strong>
                        {execution.execution_name || "Unnamed execution"}
                      </strong>

                      <small>
                        Run #{execution.execution_id}
                      </small>
                    </td>

                    <td>
                      {formatDate(
                        execution.started_at || execution.created_at
                      )}
                    </td>

                    <td>
                      <span
                        className={`report-status status-${execution.status}`}
                      >
                        {execution.status}
                      </span>
                    </td>
                      <td>
                      <strong>
                        {execution.execution_engine || "Unknown"}
                      </strong>
                      <small>
                        {execution.execution_source === "imported_report"
                          ? `Imported report · Script v${execution.javascript_script_version}`
                          : "Native execution"}
                      </small>
                    </td>
                    <td>{execution.total_test_cases}</td>

                    <td className="metric-success">
                      {execution.passed_count}
                    </td>

                    <td className="metric-danger">
                      {execution.failed_count}
                    </td>

                    <td>
                      <button
                        type="button"
                        className="report-view-button"
                        onClick={() =>
                          openExecution(execution.execution_id)
                        }
                      >
                        View Details
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

      </section>

      {/* EXECUTION DETAILS */}

      {selectedExecutionId && (
        <section className="reports-section reports-details">

          <div className="reports-section-heading">
            <div>
              <h3>Execution Details</h3>
              <p>Run #{selectedExecutionId}</p>
            </div>

            <button
              type="button"
              className="reports-close-button"
              onClick={() => {
                setSelectedExecutionId(null);
                setExecutionDetails(null);
                setDetailError("");
              }}
            >
              Close
            </button>
          </div>

          {detailLoading && (
            <div className="reports-empty">
              Loading execution details...
            </div>
          )}

          {detailError && (
            <div className="reports-alert reports-error" role="alert">
              {detailError}
            </div>
          )}

          {executionDetails && (
            <>
              <div className="reports-detail-meta">

                <div>
                  <span>Execution name</span>
                  <strong>
                    {executionDetails.execution.execution_name || "—"}
                  </strong>
                </div>

                <div>
                  <span>Application URL</span>
                  <strong>
                    {executionDetails.execution.application_url || "—"}
                  </strong>
                </div>

                <div>
                  <span>Started</span>
                  <strong>
                    {formatDate(executionDetails.execution.started_at)}
                  </strong>
                </div>

                <div>
                  <span>Completed</span>
                  <strong>
                    {formatDate(executionDetails.execution.completed_at)}
                  </strong>
                </div>
                <div>
                  <span>Execution Engine</span>
                  <strong>
                    {executionDetails.execution.execution_engine || "Unknown"}
                  </strong>
                </div>

                <div>
                  <span>Execution Source</span>
                  <strong>
                    {executionDetails.execution.execution_source === "imported_report"
                      ? "Imported Playwright JSON Report"
                      : "Native Execution"}
                  </strong>
                </div>

                {executionDetails.execution.javascript_script_id && (
                  <div>
                    <span>JavaScript Script</span>
                    <strong>
                      Script #{executionDetails.execution.javascript_script_id}
                      {" · Version "}
                      {executionDetails.execution.javascript_script_version}
                    </strong>
                  </div>
                )}
                {executionDetails.execution.execution_source === "imported_report" &&
                executionDetails.execution.imported_report_sha256 && (
                  <div>
                    <span>Imported Report SHA-256</span>
                    <strong style={{ overflowWrap: "anywhere" }}>
                      {executionDetails.execution.imported_report_sha256}
                    </strong>
                  </div>
                )}
              </div>

              {executionDetails.results.length === 0 ? (
                <div className="reports-empty">
                  No individual test results are recorded for this run.
                </div>
              ) : (
                <div className="reports-table-wrapper">
                  <table className="reports-table reports-result-table">
                    <thead>
                      <tr>
                        <th>Test Case</th>
                        <th>Requirement</th>
                        <th>Criterion</th>
                        <th>Status</th>
                        <th>Duration</th>
                        <th>Evidence</th>
                      </tr>
                    </thead>

                    <tbody>
                      {executionDetails.results.map((result) => (
                        <tr key={result.result_id}>
                          <td>
                            <strong>
                              {result.test_case_title || "—"}
                            </strong>

                            <small>
                              TC-{result.test_case_id}
                            </small>

                            {result.error_message && (
                              <p className="report-error-message">
                                {result.error_message}
                              </p>
                            )}
                          </td>

                          <td>{result.requirement_key || "—"}</td>

                          <td>{result.criterion_key || "—"}</td>

                          <td>
                            <span
                              className={`report-status status-${result.status}`}
                            >
                              {result.status}
                            </span>
                          </td>

                          <td>
                            {formatDuration(result.duration_ms)}
                          </td>

                          <td>
                            <span>
                              Screenshot:{" "}
                              {result.screenshot_available
                                ? "Available"
                                : "—"}
                            </span>

                            <br />

                            <span>
                              Trace:{" "}
                              {result.trace_available
                                ? "Available"
                                : "—"}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}

        </section>
      )}

    </section>
  );
}

export default Reports;
