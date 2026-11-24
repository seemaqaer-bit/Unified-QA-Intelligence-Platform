
import { useEffect, useState } from "react";
import Login from "./components/Login";
import Projects from "./components/Projects";
import TestCases from "./components/TestCases";
import Reports from "./components/Reports";
import ExecutionAuthorization from "./components/ExecutionAuthorization";
import DOMDiscovery from "./components/DOMDiscovery";
import Settings from "./components/Settings";
import {
  apiFetch,
  setCsrfToken,
  clearCsrfToken,
} from "./services/apiClient";
import { API_BASE_URL } from "./config/api";

const EXECUTION_STATUS_CLASSES = Object.freeze({
  passed: "execution-status-passed",
  failed: "execution-status-failed",
  running: "execution-status-running",
  timed_out: "execution-status-failed",
  error: "execution-status-failed",
  skipped: "execution-status-skipped",
});

function getExecutionStatusClass(status) {
  const normalizedStatus =
    typeof status === "string"
      ? status.trim().toLowerCase().replace(/[\s-]+/g, "_")
      : "";

  return (
    EXECUTION_STATUS_CLASSES[normalizedStatus] ||
    "execution-status-unknown"
  );
}

function formatStatusLabel(status) {
  if (typeof status !== "string" || !status.trim()) {
    return "Loading";
  }

  return status
    .trim()
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

function App() {
  const [backendStatus, setBackendStatus] = useState("Checking...");
  const [authStatus, setAuthStatus] = useState("checking");
  const [currentUser, setCurrentUser] = useState(null);
  const [authError, setAuthError] = useState("");
  const [loggingOut, setLoggingOut] = useState(false);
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
  const [dashboardLoading, setDashboardLoading] = useState(false);
  const [dashboardError, setDashboardError] = useState("");
  // Execution Readiness
  const [executionReadiness, setExecutionReadiness] = useState(null);
  const [readinessLoading, setReadinessLoading] = useState(false);
  const [readinessError, setReadinessError] = useState("");
  const [executingTestCaseId, setExecutingTestCaseId] = useState(null);
  const [executionResult, setExecutionResult] = useState(null);
  const [executionError, setExecutionError] = useState("");

  const totalAcceptanceCriteria = Number(
    requirementCoverage?.summary?.total_criteria ?? 0
  );

  const hasAcceptanceCriteria = totalAcceptanceCriteria > 0;

    useEffect(() => {
    apiFetch("/health")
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
    const controller = new AbortController();
    let active = true;

    const verifySession = async () => {
      clearCsrfToken();

      try {
        const sessionResponse = await apiFetch("/api/auth/me", {
          signal: controller.signal,
        });

        if (sessionResponse.status === 401) {
          if (active) {
            setCurrentUser(null);
            setAuthStatus("unauthenticated");
          }
          return;
        }

        if (!sessionResponse.ok) {
          throw new Error("Session verification failed.");
        }

        const userData = await sessionResponse.json();

        const csrfResponse = await apiFetch("/api/auth/csrf", {
          method: "POST",
          signal: controller.signal,
        });

        if (csrfResponse.status === 401) {
          if (active) {
            clearCsrfToken();
            setCurrentUser(null);
            setAuthStatus("unauthenticated");
          }
          return;
        }

        if (!csrfResponse.ok) {
          throw new Error("CSRF token recovery failed.");
        }

        const csrfData = await csrfResponse.json();

        if (
          typeof csrfData.csrf_token !== "string" ||
          !csrfData.csrf_token.trim()
        ) {
          throw new Error("Invalid CSRF token response.");
        }

        if (active) {
          setCsrfToken(csrfData.csrf_token);
          setCurrentUser(userData.user ?? userData);
          setAuthError("");
          setAuthStatus("authenticated");
        }
      } catch (error) {
        if (error.name === "AbortError") {
          return;
        }

        if (active) {
          clearCsrfToken();
          setCurrentUser(null);
          setAuthError("Unable to verify your session. Please try again.");
          setAuthStatus("error");
        }
      }
    };

    verifySession();

    return () => {
      active = false;
      controller.abort();
    };
    }, []);

        useEffect(() => {
    if (authStatus !== "authenticated") {
      setProjects([]);
      setSelectedProjectId("");
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    let active = true;

    setLoading(true);
    setDashboardError("");

    apiFetch("/api/projects/", {
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) {
          throw new Error("Unable to load projects");
        }

        return response.json();
      })
      .then((data) => {
        if (!active) return;

        const projectList = Array.isArray(data) ? data : [];

        setProjects(projectList);

        if (projectList.length > 0) {
          setSelectedProjectId(String(projectList[0].id));
        } else {
          setSelectedProjectId("");
        }
      })
      .catch((error) => {
        if (!active || error.name === "AbortError") return;
        setDashboardError(error.message);
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [authStatus]);

  useEffect(() => {
    if (!selectedProjectId) {
      setRequirements([]);
      setTestCases([]);
      setSummary({});
      setDailyTrends([]);
      setExecutions([]);
      setRequirementCoverage(null);
      setFailureHotspots([]);
      setHealthReport(null);
      setDashboardError("");
      setDashboardLoading(false);
      return;
    }

    let active = true;
    const controller = new AbortController();
    const projectId = selectedProjectId;

    setDashboardLoading(true);
    setDashboardError("");

    // Clear the previous project's data while the new project loads.
    setRequirements([]);
    setTestCases([]);
    setSummary({});
    setDailyTrends([]);
    setExecutions([]);
    setRequirementCoverage(null);
    setFailureHotspots([]);
    setHealthReport(null);

    const endpoints = [
      {
        key: "requirements",
        url: `/api/projects/${encodeURIComponent(projectId)}/requirements/`,
      },
      {
        key: "testCases",
        url: `/api/projects/${encodeURIComponent(projectId)}/test-cases/`,
      },
      {
        key: "overview",
        url: `/api/projects/${encodeURIComponent(projectId)}/analytics/overview`,
      },
      {
        key: "executions",
        url: `/api/projects/${encodeURIComponent(projectId)}/executions/`,
      },
      {
        key: "coverage",
        url: `/api/projects/${encodeURIComponent(projectId)}/analytics/requirement-coverage`,
      },
      {
        key: "hotspots",
        url: `/api/projects/${encodeURIComponent(projectId)}/analytics/failure-hotspots`,
      },
      {
        key: "health",
        url: `/api/projects/${encodeURIComponent(projectId)}/analytics/health-report`,
      },
    ];

    Promise.allSettled(
      endpoints.map(async (endpoint) => {
        const response = await apiFetch(endpoint.url, {
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }

        return [endpoint.key, await response.json()];
      })
    )
      .then((results) => {
        if (!active) return;

        const data = {};
        const failures = [];

        results.forEach((result, index) => {
          if (result.status === "fulfilled") {
            const [key, value] = result.value;
            data[key] = value;
          } else {
            failures.push(
              `${endpoints[index].key}: ${result.reason?.message || "Request failed"}`
            );
          }
        });

        setRequirements(data.requirements?.requirements || []);
        setTestCases(data.testCases?.test_cases || []);
        setSummary(data.overview?.summary || {});
        setDailyTrends(data.overview?.daily_trends || []);
        setExecutions(data.executions?.executions || []);
        setRequirementCoverage(data.coverage || null);
        setFailureHotspots(data.hotspots?.failure_hotspots || []);
        setHealthReport(data.health || null);

        setDashboardError(
          failures.length
            ? `Some dashboard data could not be loaded: ${failures.join("; ")}`
            : ""
        );
      })
      .catch((error) => {
        if (active) {
          setDashboardError(error.message || "Unable to load dashboard data.");
        }
      })
      .finally(() => {
        if (active) {
          setDashboardLoading(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
    };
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
        const response = await apiFetch(
          `/api/projects/${encodeURIComponent(selectedProjectId)}/execution-readiness/`,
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
    const response = await apiFetch(
      `/api/projects/${encodeURIComponent(selectedProjectId)}/test-cases/${encodeURIComponent(testCaseId)}/execute`,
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
    const readinessResponse = await apiFetch(
      `/api/projects/${encodeURIComponent(selectedProjectId)}/execution-readiness/`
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
  const handleLogout = async () => {
  if (loggingOut) return;

  setLoggingOut(true);
  setDashboardError("");

  try {
    const response = await apiFetch("/api/auth/logout", {
      method: "POST",
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(
        data.detail || "Unable to sign out. Please try again."
      );
    }

    clearCsrfToken();
    setCurrentUser(null);
    setAuthError("");
    setAuthStatus("unauthenticated");
  } catch (error) {
    setDashboardError(
      error.message || "Logout failed. Please try again."
    );
  } finally {
    setLoggingOut(false);
  }
  };
  const navigationItems = [
    "Dashboard",
    "Projects",
    "Requirements",
    "Test Cases",
    "Test Execution",
    "DOM Discovery",
    "Reports",
    "Settings",
  ];

    if (authStatus === "checking") {
    return (
      <div className="auth-screen">
        <p>Checking your session...</p>
      </div>
    );
  }

  if (authStatus === "error") {
    return (
      <div className="auth-screen">
        <div className="auth-card">
          <h2>Authentication Error</h2>
          <p>{authError}</p>
          <button
            type="button"
            onClick={() => window.location.reload()}
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  if (authStatus === "unauthenticated") {
    return (
      <Login
        onLoginSuccess={(user, csrfToken) => {
          setCsrfToken(csrfToken);
          setCurrentUser(user);
          setAuthError("");
          setAuthStatus("authenticated");
        }}
      />
    );
  }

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

              <div className="profile-actions">
                <div className="profile">
                  {currentUser?.display_name || currentUser?.email || "User"}
                </div>

                <button
                  type="button"
                  className="logout-button"
                  onClick={handleLogout}
                  disabled={loggingOut}
                >
                  {loggingOut ? "Signing out..." : "Logout"}
                </button>
              </div>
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
         ) : activePage === "DOM Discovery" ? (
          <DOMDiscovery projectId={selectedProjectId} />
         ) : activePage === "Settings" ? (
          <Settings backendStatus={backendStatus} />
         ) : activePage === "Dashboard" ? (

          <>
            {loading && projects.length === 0 && (
              <section className="workspace-card" role="status">
                Loading projects...
              </section>
            )}

            {dashboardLoading && (
              <section className="workspace-card" role="status">
                Loading dashboard data for the selected project...
              </section>
            )}

            {dashboardError && (
              <section className="workspace-card" role="alert">
                <h3>Dashboard Data Notice</h3>
                <p>{dashboardError}</p>
              </section>
            )}

            {projects.length === 0 && !loading && !dashboardError && (
              <section className="workspace-card">
                <h3>No Projects Available</h3>
                <p>Create a project to view its quality metrics and analytics.</p>
              </section>
            )}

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
                <small>{API_BASE_URL.replace(/^https?:\/\//, "")}</small>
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
                       {hasAcceptanceCriteria
                        ? `${requirementCoverage?.summary?.linked_coverage_percent ?? 0}%`
                        : "—"}
                      </strong>
                      <small>Linked</small>
                    </div>
                  </div>

                  <h3>Requirement Coverage</h3>
                  <p>
                    {hasAcceptanceCriteria ? (
                      <>
                        {requirementCoverage?.summary?.linked_criteria ?? 0} of{" "}
                        {totalAcceptanceCriteria} criteria linked
                      </>
                    ) : (
                      "No acceptance criteria defined"
                    )}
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
                        {hasAcceptanceCriteria
                        ? `${requirementCoverage?.summary?.approved_coverage_percent ?? 0}%`
                        : "—"}
                      </strong>
                      <small>Approved</small>
                    </div>
                  </div>

                  <h3>Approved Coverage</h3>
                  <p>
                    {hasAcceptanceCriteria ? (
                      <>
                        {requirementCoverage?.summary?.approved_covered_criteria ?? 0} of{" "}
                        {totalAcceptanceCriteria} criteria approved
                      </>
                    ) : (
                      "No acceptance criteria defined"
                    )}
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

                  {Array.isArray(requirement.criteria) && requirement.criteria.length > 0 ? (
                      requirement.criteria.map((criterion) => (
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
                      ))
                    ) : (
                      <p className="note">No acceptance criteria defined for this requirement.</p>
                    )}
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
                {formatStatusLabel(healthReport?.overall_status)}
              </span>
            </div>
          </section>

          {/* Recent Test Executions */}
          <section className="workspace-card">
            <h2>Recent Test Executions</h2>
            <p className="note">
              Latest execution records for the selected project.
            </p>

            {executions.length === 0 ? (
              <p>No execution history is available for this project.</p>
            ) : (
              <div className="dashboard-executions-list">
                {executions.slice(0, 5).map((execution) => (
                  <article
                    className="dashboard-execution-row"
                    key={execution.execution_id}
                  >
                    <div className="dashboard-execution-heading">
                      <div>
                        <strong>
                          {execution.execution_name ||
                            `Execution #${execution.execution_id}`}
                        </strong>
                        <small>
                          Execution ID: {execution.execution_id}
                        </small>
                      </div>

                      <span
                        className={`coverage-status ${getExecutionStatusClass(
                          execution.status
                        )}`}
                      >
                        {execution.status || "Unknown"}
                      </span>
                    </div>

                    <div className="dashboard-execution-metadata">
                      <span>
                        Engine: {execution.execution_engine || "Unknown"}
                      </span>
                      <span>
                        Source: {execution.execution_source || "Unknown"}
                      </span>
                      <span>
                        Created: {execution.created_at || "Not available"}
                      </span>
                    </div>

                    <div className="dashboard-trend-counts">
                      <span>Total: {execution.total_test_cases ?? 0}</span>
                      <span>Passed: {execution.passed_count ?? 0}</span>
                      <span>Failed: {execution.failed_count ?? 0}</span>
                      <span>Timed out: {execution.timed_out_count ?? 0}</span>
                      <span>Errors: {execution.error_count ?? 0}</span>
                      <span>Skipped: {execution.skipped_count ?? 0}</span>
                    </div>

                    <div className="dashboard-execution-metadata">
                      <span>Attempts: {execution.attempt_count ?? 1}</span>
                      <span>Retries: {execution.retry_count ?? 0}</span>
                      <span>
                        Flaky: {execution.flaky ? "Yes" : "No"}
                      </span>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>

          {/* Daily Execution Trends */}
          <section className="workspace-card">
            <h2>Daily Execution Trends</h2>
            <p className="note">
              Execution activity and test-result distribution from the
              selected project's analytics period.
            </p>

            {dailyTrends.length === 0 ? (
              <p>No daily execution trend data available for this project.</p>
            ) : (
              <div className="dashboard-trends-list">
                {dailyTrends.map((day) => (
                  <article
                    className="dashboard-trend-row"
                    key={day.execution_date}
                  >
                    <div className="dashboard-trend-heading">
                      <strong>{day.execution_date}</strong>
                      <small>
                        {day.execution_count ?? 0} executions |{" "}
                        {day.test_count ?? 0} test results
                      </small>
                    </div>

                    <div className="dashboard-trend-counts">
                      <span>Passed: {day.passed_count ?? 0}</span>
                      <span>Failed: {day.failed_count ?? 0}</span>
                      <span>Timed out: {day.timed_out_count ?? 0}</span>
                      <span>Errors: {day.error_count ?? 0}</span>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>

          {/* Failure Hotspots */}
          <section className="workspace-card">
            <h2>Failure Hotspots</h2>

            <div className="failure-hotspot-summary">
              <strong>{failureHotspots.length}</strong>
              <span>Identified failure hotspots</span>
            </div>

            {failureHotspots.length === 0 ? (
              <p>No failure hotspots recorded for this project.</p>
            ) : (
              <div className="dashboard-hotspots-list">
                {failureHotspots.map((hotspot, index) => (
                  <article
                    className="dashboard-hotspot-row"
                    key={`${hotspot.test_case_id ?? hotspot.test_case_title ?? "unknown"}-${hotspot.last_failure_at ?? index}`}
                  >
                    <div className="dashboard-hotspot-heading">
                      <strong>
                        {hotspot.test_case_title || "Unknown test case"}
                      </strong>
                      <span>
                        {hotspot.failure_count ?? 0} total failures
                      </span>
                    </div>

                    <div className="dashboard-trend-counts">
                      <span>Failed: {hotspot.failed_count ?? 0}</span>
                      <span>Timed out: {hotspot.timed_out_count ?? 0}</span>
                      <span>Errors: {hotspot.error_count ?? 0}</span>
                    </div>

                    <small>
                      Last failure: {hotspot.last_failure_at || "Not available"}
                    </small>
                  </article>
                ))}
              </div>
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

