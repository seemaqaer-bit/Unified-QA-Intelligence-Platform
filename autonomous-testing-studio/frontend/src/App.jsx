
import { useEffect, useState } from "react";
import Projects from "./components/Projects";
import TestCases from "./components/TestCases";
import Reports from "./components/Reports";
import ExecutionAuthorization from "./components/ExecutionAuthorization";


function App() {
  const [backendStatus, setBackendStatus] = useState("Checking...");
  const [activePage, setActivePage] = useState("Dashboard");
  const [requirementCoverage, setRequirementCoverage] = useState(null);
  const [failureHotspots, setFailureHotspots] = useState([]);
  const [healthReport, setHealthReport] = useState(null);
  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [requirements, setRequirements] = useState([]);
  const [testCases, setTestCases] = useState([]);
  const [executions, setExecutions] = useState([]);
  const [summary, setSummary] = useState({});
  const [dailyTrends, setDailyTrends] = useState([]);
  const [loading, setLoading] = useState(false);
  const [dashboardError, setDashboardError] = useState("");
  // Execution Readiness
  const [executionReadiness, setExecutionReadiness] = useState(null);
  const [readinessLoading, setReadinessLoading] = useState(false);
  const [readinessError, setReadinessError] = useState("");
  const [executingTestCaseId, setExecutingTestCaseId] = useState(null);
  const [executionResult, setExecutionResult] = useState(null);
  const [executionError, setExecutionError] = useState("");


  useEffect(() => {
    fetch("http://127.0.0.1:8010/health")
      .then((response) => {
        if (!response.ok) {
          throw new Error("Backend unavailable");
        }
        return response.json();
      })
      .then((data) => setBackendStatus(data.status))
      .catch(() => setBackendStatus("Disconnected"));
  }, []);

  useEffect(() => {
  setLoading(true);

  fetch("http://127.0.0.1:8010/api/projects/")
    .then((response) => {
      if (!response.ok) {
        throw new Error("Unable to load projects");
      }
      return response.json();
    })
    .then((data) => {
      const projectList = Array.isArray(data) ? data : [];

      setProjects(projectList);

      if (projectList.length > 0) {
        setSelectedProjectId(String(projectList[0].id));
      }
    })
    .catch((error) => {
      setDashboardError(error.message);
    })
    .finally(() => {
      setLoading(false);
    });
  }, []);

  useEffect(() => {
  if (!selectedProjectId) return;

  setLoading(true);
  setDashboardError("");

  const projectId = selectedProjectId;

  const endpoints = [
    {
      key: "requirements",
      url: `http://127.0.0.1:8010/api/projects/${projectId}/requirements/`,
    },
    {
      key: "testCases",
      url: `http://127.0.0.1:8010/api/projects/${projectId}/test-cases/`,
    },
    {
      key: "overview",
      url: `http://127.0.0.1:8010/api/projects/${projectId}/analytics/overview`,
    },
    {
      key: "executions",
      url: `http://127.0.0.1:8010/api/projects/${projectId}/executions/`,
    },
    {
      key: "coverage",
      url: `http://127.0.0.1:8010/api/projects/${projectId}/analytics/requirement-coverage`,
    },
    {
      key: "hotspots",
      url: `http://127.0.0.1:8010/api/projects/${projectId}/analytics/failure-hotspots`,
    },
    {
      key: "health",
      url: `http://127.0.0.1:8010/api/projects/${projectId}/analytics/health-report`,
    },
  ];

  Promise.all(
    endpoints.map(async (endpoint) => {
      const response = await fetch(endpoint.url);

      if (!response.ok) {
        throw new Error(`Failed to load ${endpoint.key}`);
      }

      return [endpoint.key, await response.json()];
    })
  )
    .then((results) => {
      const data = Object.fromEntries(results);

      setRequirements(data.requirements?.requirements || []);
      setTestCases(data.testCases?.test_cases || []);
      setSummary(data.overview?.summary || {});
      setDailyTrends(data.overview?.daily_trends || []);
      setExecutions(data.executions?.executions || []);

      setRequirementCoverage(data.coverage || null);
      setFailureHotspots(data.hotspots?.failure_hotspots || []);
      setHealthReport(data.health || null);
    })
    .catch((error) => {
      setDashboardError(error.message);
    })
    .finally(() => {
      setLoading(false);
    });
  }, [selectedProjectId]);

    // Load Execution Readiness
  useEffect(() => {
    if (!selectedProjectId || activePage !== "Test Execution") {
      return;
    }

    const controller = new AbortController();

    const loadExecutionReadiness = async () => {
      setReadinessLoading(true);
      setReadinessError("");

      try {
        const response = await fetch(
          `http://127.0.0.1:8010/api/projects/${selectedProjectId}/execution-readiness/`,
          { signal: controller.signal }
        );

        if (!response.ok) {
          throw new Error("Unable to load execution readiness.");
        }

        const data = await response.json();

        setExecutionReadiness(data);
      } catch (error) {
        if (error.name !== "AbortError") {
          setReadinessError(error.message);
        }
      } finally {
        if (!controller.signal.aborted) {
          setReadinessLoading(false);
        }
      }
    };

    loadExecutionReadiness();

    return () => controller.abort();

    }, [selectedProjectId, activePage]);
    async function handleExecuteTestCase(testCaseId) {
  if (!selectedProjectId) return;

  setExecutingTestCaseId(testCaseId);
  setExecutionError("");
  setExecutionResult(null);

  try {
    const response = await fetch(
      `http://127.0.0.1:8010/api/projects/${selectedProjectId}/test-cases/${testCaseId}/execute`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({}),
      }
    );

    const data = await response.json();

    if (!response.ok) {
      const detail = data.detail;

      throw new Error(
        typeof detail === "string"
          ? detail
          : detail?.message || JSON.stringify(detail) ||
            "Test execution failed."
      );
    }

    setExecutionResult(data);

    // Refresh execution readiness after the run.
    const readinessResponse = await fetch(
      `http://127.0.0.1:8010/api/projects/${selectedProjectId}/execution-readiness/`
    );

    if (readinessResponse.ok) {
      setExecutionReadiness(await readinessResponse.json());
    }

  } catch (error) {
    setExecutionError(error.message);
  } finally {
    setExecutingTestCaseId(null);
  }
  }
  const navigationItems = [
    "Dashboard",
    "Projects",
    "Requirements",
    "Test Cases",
    "Test Execution",
    "Reports",
    "Settings",
  ];

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-icon">AI</span>
          <div>
            <h2>Autonomous</h2>
            <p>Testing Studio</p>
          </div>
        </div>

        <nav>
          {navigationItems.map((item) => (
            <div
              key={item}
              className={`nav-item ${activePage === item ? "active" : ""}`}
              onClick={() => setActivePage(item)}
            >
              {item}
            </div>
          ))}
        </nav>

        <div className="sidebar-footer">
          Independent QA Platform
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div>
            <p className="eyebrow">AUTONOMOUS QUALITY ENGINEERING</p>
            <h1>{activePage}</h1>
          </div>

          <div className="topbar-actions">
              <select
                value={selectedProjectId}
                onChange={(e) => setSelectedProjectId(e.target.value)}
                disabled={projects.length === 0}
              >
                {projects.length === 0 ? (
                  <option value="">No projects available</option>
                ) : (
                  projects.map((project) => (
                    <option key={project.id} value={String(project.id)}>
                      {project.name}
                    </option>
                  ))
                )}
              </select>

              <div className="profile">QA Workspace</div>
            </div>
        </header>

        {activePage === "Projects" ? (
              <Projects projectId={selectedProjectId} />
          ) : activePage === "Requirements" ? (
            <Projects
                  view="requirements"
                  projectId={selectedProjectId}
                  onProjectChange={setSelectedProjectId}
                />
                    ) : activePage === "Test Cases" ? (
            <TestCases projectId={selectedProjectId}
                    onProjectChange={setSelectedProjectId}
                  />
                  
                  ) : activePage === "Reports" ? (
            <Reports projectId={selectedProjectId} 
                onProjectChange={setSelectedProjectId}
                    />
                  ) : activePage === "Test Execution" ? (
                      <>
            <ExecutionAuthorization
                projectId={selectedProjectId}
                onAuthorizationChange={() => {
                  setExecutionReadiness(null);
                }}
              />
              <section className="workspace-card execution-readiness-card">
                <h2>Execution Readiness</h2>
                <p className="note">
                  Review authorization, test-case approvals and execution blockers
                  before starting a test run.
                </p>

                {readinessLoading && (
                  <p>Loading execution readiness...</p>
                )}

                {readinessError && (
                  <p className="health-status health-error">
                    {readinessError}
                  </p>
                )}

                {executionReadiness && (
                  <>
                    <div className="status-grid">
                      <article className="status-card">
                        <span className="card-label">Total Test Cases</span>
                        <strong>{executionReadiness.total_test_cases}</strong>
                      </article>

                      <article className="status-card">
                        <span className="card-label">Ready to Execute</span>
                        <strong>{executionReadiness.ready_count}</strong>
                      </article>

                      <article className="status-card">
                        <span className="card-label">Blocked</span>
                        <strong>{executionReadiness.blocked_count}</strong>
                      </article>

                      <article className="status-card">
                        <span className="card-label">Authorization</span>
                        <strong>
                          {executionReadiness.authorization_confirmed
                            ? "Active"
                            : "Not Confirmed"}
                        </strong>
                      </article>
                    </div>

                    <div className="health-overall">
                      <strong>Project</strong>
                      <span>{executionReadiness.project_name}</span>
                    </div>

                    <div className="health-overall">
                      <strong>Application URL</strong>
                      <span>{executionReadiness.application_url}</span>
                    </div>

                    <div className="health-overall">
                      <strong>Environment</strong>
                      <span>{executionReadiness.environment}</span>
                    </div>

                    <div className="health-overall">
                      <strong>Authorization Scope</strong>
                      <span>
                        {executionReadiness.authorization_scope || "Not configured"}
                      </span>
                    </div>
                  </>
                )}
              </section>

              {executionReadiness && (
                <section className="workspace-card execution-readiness-card">
                  <h2>Test Case Readiness Details</h2>
                  {executionError && (
                      <div className="project-message error" role="alert">
                        {executionError}
                      </div>
                    )}

                    {executionResult && (
                      <div className="workspace-card">
                        <h3>Latest Execution Result</h3>

                        <p>
                          <strong>Execution ID:</strong> {executionResult.execution_id}
                        </p>

                        <p>
                          <strong>Test Case:</strong> TC-{executionResult.test_case_id}
                        </p>

                        <p>
                          <strong>Status:</strong> {executionResult.status}
                        </p>

                        <p>
                          <strong>Duration:</strong> {executionResult.duration_ms} ms
                        </p>

                        {executionResult.error_message && (
                          <p className="health-status health-error">
                            {executionResult.error_message}
                          </p>
                        )}

                        <p>{executionResult.message}</p>
                      </div>
                    )}
                  {executionReadiness.test_cases.length === 0 ? (
                    <p>No test cases found for this project.</p>
                  ) : (
                    executionReadiness.test_cases.map((testCase) => (
                      <div
                        className="criterion-row"
                        key={testCase.test_case_id}
                      >
                        <div className="criterion-information">
                          <strong>
                            TC-{String(testCase.test_case_id).padStart(3, "0")}
                            {" - "}
                            {testCase.title}
                          </strong>

                          <p>
                            Status: {testCase.readiness_status}
                          </p>

                          <small>
                            Blockers: {testCase.blocker_count}
                          </small>

                          {testCase.blockers?.length > 0 && (
                            <ul>
                              {testCase.blockers.map((blocker, index) => (
                                <li key={`${blocker.code}-${index}`}>
                                  <strong>{blocker.code}:</strong>{" "}
                                  {blocker.message}
                                </li>
                              ))}
                            </ul>
                          )}
                          {testCase.ready && (
                            <button
                              type="button"
                              disabled={executingTestCaseId !== null}
                              onClick={() =>
                                handleExecuteTestCase(testCase.test_case_id)
                              }
                            >
                              {executingTestCaseId === testCase.test_case_id
                                ? "Executing..."
                                : "Execute Test Case"}
                            </button>
                          )}
                        </div>

                        <span
                          className={`coverage-status ${
                            testCase.ready
                              ? "coverage-approved"
                              : "coverage-pending"
                          }`}
                        >
                          {testCase.ready ? "Ready" : "Blocked"}
                        </span>
                      </div>
                    ))
                  )}
                </section>
              )}
            </>
         ) : activePage === "Dashboard" ? (

          <>
            <section className="welcome">
              <div>
                <p className="eyebrow">WELCOME TO YOUR WORKSPACE</p>
                <h2>AI Autonomous Testing Studio</h2>
                <p>
                  Transform requirements into test cases, automated scripts
                  and actionable quality insights.
                </p>
              </div>

              <div className="welcome-symbol">AI</div>
            </section>

            <section className="status-grid">
              <article className="status-card">
                <span className="card-label">Backend Service</span>
                <strong className={backendStatus === "healthy" ? "online" : "offline"}>
                  {backendStatus}
                </strong>
                <small>127.0.0.1:8010</small>
              </article>

              <article className="status-card">
                <span className="card-label">Projects</span>
                <strong>{projects.length}</strong>
                <small>Project workspace</small>
              </article>

              <article className="status-card">
                <span className="card-label">Requirements</span>
                <strong>{requirements.length}</strong>
                <small>Project requirements</small>
              </article>

              <article className="status-card">
                <span className="card-label">Test Cases</span>
                <strong>{testCases.length}</strong>
                <small>Generated test cases</small>
              </article>

              <article className="status-card">
                <span className="card-label">Test Executions</span>
                <strong>{summary.total_executions ?? 0}</strong>
                <small>Recorded executions</small>
              </article>
            </section>

            {/* Circular Quality Metrics */}
            <section className="workspace-card">
              <h2>Quality Metrics Overview</h2>
              <p className="note">
                Live quality indicators for the selected project.
              </p>

              <div className="circle-chart-grid">

                {/* Linked Coverage */}
                <div className="circle-chart-card">
                  <div
                    className="circle-chart linked-chart"
                    style={{
                      "--chart-value": `${Math.min(
                        100,
                        Math.max(
                          0,
                          Number(
                            requirementCoverage?.summary?.linked_coverage_percent ?? 0
                          )
                        )
                      )}%`,
                    }}
                  >
                    <div className="circle-chart-inner">
                      <strong>
                        {requirementCoverage?.summary?.linked_coverage_percent ?? 0}%
                      </strong>
                      <small>Linked</small>
                    </div>
                  </div>

                  <h3>Requirement Coverage</h3>
                  <p>
                    {requirementCoverage?.summary?.linked_criteria ?? 0} of{" "}
                    {requirementCoverage?.summary?.total_criteria ?? 0} criteria linked
                  </p>
                </div>

                {/* Approved Coverage */}
                <div className="circle-chart-card">
                  <div
                    className="circle-chart approved-chart"
                    style={{
                      "--chart-value": `${Math.min(
                        100,
                        Math.max(
                          0,
                          Number(
                            requirementCoverage?.summary?.approved_coverage_percent ?? 0
                          )
                        )
                      )}%`,
                    }}
                  >
                    <div className="circle-chart-inner">
                      <strong>
                        {requirementCoverage?.summary?.approved_coverage_percent ?? 0}%
                      </strong>
                      <small>Approved</small>
                    </div>
                  </div>

                  <h3>Approved Coverage</h3>
                  <p>
                    {requirementCoverage?.summary?.approved_covered_criteria ?? 0} of{" "}
                    {requirementCoverage?.summary?.total_criteria ?? 0} criteria approved
                  </p>
                </div>

                {/* Test Case Approval */}
                <div className="circle-chart-card">
                  <div
                    className="circle-chart test-approval-chart"
                    style={{
                      "--chart-value": `${Math.min(
                        100,
                        Math.max(
                          0,
                          Number(healthReport?.test_case_review?.approval_rate ?? 0)
                        )
                      )}%`,
                    }}
                  >
                    <div className="circle-chart-inner">
                      <strong>
                        {healthReport?.test_case_review?.approval_rate ?? 0}%
                      </strong>
                      <small>Approved</small>
                    </div>
                  </div>

                  <h3>Test Case Approval</h3>
                  <p>
                    {healthReport?.test_case_review?.approved_test_cases ?? 0} of{" "}
                    {healthReport?.test_case_review?.total_test_cases ?? 0} test cases approved
                  </p>
                </div>

              </div>
            </section>

            <section className="workspace-card">
              <h2>Testing Lifecycle</h2>

              <div className="lifecycle">
                {[
                  "Requirements",
                  "Test Design",
                  "Automation",
                  "Execution",
                  "Analysis",
                ].map((step, index) => (
                  <div className="lifecycle-step" key={step}>
                    <span>{String(index + 1).padStart(2, "0")}</span>
                    <strong>{step}</strong>
                  </div>
                ))}
              </div>

              <p className="note">
                Your autonomous testing workspace is ready for configuration.
              </p>
            </section>

          {/* Requirement Coverage */}
          <section className="workspace-card">
            <h2>Requirement Coverage Intelligence</h2>

            
              <div className="status-grid">
                <article className="status-card">
                  <span className="card-label">Criteria Needing Review</span>
                  <strong>
                    {requirementCoverage?.summary?.criteria_needing_approval ?? 0}
                  </strong>
                  <small>Awaiting test case approval</small>
                </article>

                <article className="status-card">
                  <span className="card-label">Unlinked Criteria</span>
                  <strong>
                    {requirementCoverage?.summary?.unlinked_criteria ?? 0}
                  </strong>
                  <small>Without linked test cases</small>
                </article>
              </div>


            <details className="criteria-collapsible">
              <summary className="criteria-summary">
                Acceptance Criteria Status
              </summary>

            {!requirementCoverage?.requirements?.length ? (
              <p>No requirement coverage data available.</p>
            ) : (
              requirementCoverage.requirements.map((requirement) => (
                <div key={requirement.requirement_id}>
                  <h4>
                    {requirement.requirement_key} - {requirement.title}
                  </h4>

                  {requirement.criteria.map((criterion) => (
                    <div className="criterion-row" key={criterion.criterion_id}>
                      <div className="criterion-information">
                        <strong>{criterion.criterion_key}</strong>
                        <p>{criterion.description}</p>
                        <small>
                          Linked: {criterion.linked_test_cases} |
                          Approved: {criterion.approved_test_cases} |
                          Pending: {criterion.pending_test_cases} |
                          Rejected: {criterion.rejected_test_cases}
                        </small>
                      </div>

                      <span
                        className={`coverage-status ${
                          criterion.coverage_status === "covered"
                            ? "coverage-approved"
                            : "coverage-pending"
                        }`}
                      >
                        {criterion.coverage_status === "covered"
                          ? "Covered"
                          : "Needs Review"}
                      </span>
                    </div>
                  ))}
                </div>
              ))
            )}
            </details>
          </section>

          {/* QA Health Intelligence */}
          <section className="workspace-card">
            <h2>QA Health Intelligence</h2>

            {healthReport?.health_indicators?.length ? (
              healthReport.health_indicators
                .filter(
                  (indicator) => indicator.name === "Execution Success Rate"
                )
                .map((indicator) => (
                <div className="health-indicator" key={indicator.name}>
                  <strong>{indicator.name}</strong>

                  <span className={`health-status health-${indicator.status}`}>
                    {indicator.value == null
                      ? "No data"
                      : `${indicator.value}${indicator.unit}`}
                  </span>

                  <p>{indicator.description}</p>
                </div>
              ))
            ) : (
              <p>QA health information is not available.</p>
            )}

            <div className="health-overall">
              <strong>Overall QA Status</strong>
              <span className="coverage-status coverage-pending">
                {healthReport?.overall_status || "Loading"}
              </span>
            </div>
          </section>

          {/* Failure Hotspots */}
          <section className="workspace-card">
            <h2>Failure Hotspots</h2>

            <div className="failure-hotspot-summary">
              <strong>{failureHotspots.length}</strong>
              <span>Identified failure hotspots</span>
            </div>

            {failureHotspots.length === 0 && (
              <p>No failure hotspots recorded for this project.</p>
            )}
          </section>

          </>
        ) : (
          <section className="workspace-card">
            <h2>{activePage}</h2>
            <p>
              This module will be developed in the next development phase.
            </p>
          </section>
        )}
      </main>
    </div>
  );
}

export default App;
