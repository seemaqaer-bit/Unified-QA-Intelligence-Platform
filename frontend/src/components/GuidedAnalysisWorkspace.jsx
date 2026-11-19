
import React, { useCallback, useEffect, useState } from "react";
import "./GuidedAnalysisWorkspace.css";

const API_URL = "http://127.0.0.1:8000";

function GuidedAnalysisWorkspace({ selectedProject }) {
  const [projects, setProjects] = useState([]);
  const [projectId, setProjectId] = useState(
    selectedProject?.id ? String(selectedProject.id) : ""
  );
  const [services, setServices] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [selectedSession, setSelectedSession] = useState(null);
  const [loading, setLoading] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
    // Findings Management state
  const [findings, setFindings] = useState([]);
  const [findingsLoading, setFindingsLoading] = useState(false);
  const [findingsError, setFindingsError] = useState("");
  const [severityFilter, setSeverityFilter] = useState("all");
  const [findingStatusFilter, setFindingStatusFilter] = useState("all");
  const [updatingFindingId, setUpdatingFindingId] = useState(null);
    // Remediation History state
  const [findingHistory, setFindingHistory] = useState({});
  const [historyLoadingId, setHistoryLoadingId] = useState(null);
  const [expandedHistory, setExpandedHistory] = useState({});
  const [historyError, setHistoryError] = useState("");

  const loadProjects = useCallback(async () => {
    try {
      const response = await fetch(`${API_URL}/api/projects`);
      if (!response.ok) throw new Error("Unable to load registered projects.");

      const data = await response.json();
      const items = Array.isArray(data)
        ? data
        : data.projects || data.items || [];

      setProjects(items);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  const loadServices = useCallback(async () => {
    try {
      const response = await fetch(
        `${API_URL}/api/analysis-workspace/services`
      );
      if (!response.ok) throw new Error("Unable to load analysis services.");

      const data = await response.json();
      setServices(data.services || []);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  const loadHistory = useCallback(async (id) => {
    if (!id) {
      setSessions([]);
      setSelectedSession(null);
      return;
    }

    try {
      const response = await fetch(
        `${API_URL}/api/analysis-workspace/projects/${id}/sessions`
      );
      if (!response.ok) throw new Error("Unable to load analysis history.");

      const data = await response.json();
      setSessions(data.sessions || []);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  const loadSessionDetails = useCallback(async (sessionId) => {
    try {
      const response = await fetch(
        `${API_URL}/api/analysis-workspace/sessions/${sessionId}`
      );
      if (!response.ok) throw new Error("Unable to load analysis result.");

      const data = await response.json();
      setSelectedSession(data.session || null);
    } catch (err) {
      setError(err.message);
    }
  }, []);
    const loadFindings = useCallback(async (sessionId) => {
    if (!sessionId) {
      setFindings([]);
      return;
    }

    setFindingsLoading(true);
    setFindingsError("");

    try {
      // Synchronize technical findings from the completed analysis.
      const syncResponse = await fetch(
        `${API_URL}/api/analysis-findings/sessions/${sessionId}/synchronize`,
        { method: "POST" }
      );

      if (!syncResponse.ok) {
        throw new Error("Unable to synchronize analysis findings.");
      }

      // Load persisted findings and their remediation statuses.
      const response = await fetch(
        `${API_URL}/api/analysis-findings/sessions/${sessionId}`
      );

      if (!response.ok) {
        throw new Error("Unable to load analysis findings.");
      }

      const data = await response.json();
      setFindings(data.findings || []);
    } catch (err) {
      setFindingsError(err.message);
      setFindings([]);
    } finally {
      setFindingsLoading(false);
    }
     }, []);

    const loadFindingHistory = useCallback(async (findingId) => {
    setHistoryLoadingId(findingId);
    setHistoryError("");

    try {
      const response = await fetch(
        `${API_URL}/api/analysis-findings/${findingId}/history`
      );

      if (!response.ok) {
        throw new Error("Unable to load remediation history.");
      }

      const data = await response.json();

      setFindingHistory((previous) => ({
        ...previous,
        [findingId]: data.history || []
      }));
    } catch (err) {
      setHistoryError(err.message);
    } finally {
      setHistoryLoadingId(null);
    }
    }, []);

    const updateFindingStatus = useCallback(
    async (findingId, newStatus) => {
      setUpdatingFindingId(findingId);
      setFindingsError("");

      try {
        const response = await fetch(
          `${API_URL}/api/analysis-findings/${findingId}/status`,
          {
            method: "PATCH",
            headers: {
              "Content-Type": "application/json"
            },
            body: JSON.stringify({
              status: newStatus
            })
          }
        );

        const data = await response.json();

        if (!response.ok) {
          throw new Error(
            data.detail || "Unable to update finding status."
          );
        }

        setFindings((previousFindings) =>
          previousFindings.map((finding) =>
            finding.id === findingId
              ? data.finding
              : finding
          )
        );
      } catch (err) {
        setFindingsError(err.message);
      } finally {
        setUpdatingFindingId(null);
      }
    },
    []
  );

  useEffect(() => {
    loadProjects();
    loadServices();
  }, [loadProjects, loadServices]);

  useEffect(() => {
    if (selectedProject?.id) {
      setProjectId(String(selectedProject.id));
    }
  }, [selectedProject]);

  useEffect(() => {
    loadHistory(projectId);
  }, [projectId, loadHistory]);

    useEffect(() => {
    if (selectedSession?.status === "completed") {
      loadFindings(selectedSession.id);
    } else {
      setFindings([]);
    }
  }, [selectedSession?.id, selectedSession?.status, loadFindings]);

  useEffect(() => {
    const hasActiveSession = sessions.some(
      (session) =>
        session.status === "pending" || session.status === "running"
    );

    if (!hasActiveSession || !projectId) return undefined;

    const timer = setInterval(() => {
      loadHistory(projectId);
      if (selectedSession?.id) {
        loadSessionDetails(selectedSession.id);
      }
    }, 2000);

    return () => clearInterval(timer);
  }, [sessions, projectId, selectedSession?.id, loadHistory, loadSessionDetails]);

  const startAnalysis = async () => {
    if (!projectId) {
      setError("Please select a project first.");
      return;
    }

    setStarting(true);
    setError("");
    setSelectedSession(null);

    try {
      const response = await fetch(
        `${API_URL}/api/analysis-workspace/projects/${projectId}/sessions`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            service_id: "project_understanding"
          })
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Unable to start analysis.");
      }

      await loadHistory(projectId);

      if (data.session?.id) {
        await loadSessionDetails(data.session.id);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setStarting(false);
    }
  };

  const formatDate = (value) => {
    if (!value) return "—";
    return new Date(value).toLocaleString();
  };

  const result = selectedSession?.result;
const projectSummary = result?.project_summary || {};
const serviceDiscovery = result?.service_discovery || {};
const architecture = result?.architecture_analysis || {};
const dependency = result?.dependency_analysis || {};
const versionAnalysis = dependency.version_analysis || {};
const riskAnalysis = dependency.risk_analysis || {};

const status = selectedSession?.status;
const filteredFindings = findings.filter((finding) => {
  const matchesSeverity =
    severityFilter === "all" ||
    finding.severity === severityFilter;

  const matchesStatus =
    findingStatusFilter === "all" ||
    finding.status === findingStatusFilter;

  return matchesSeverity && matchesStatus;
});

const findingCounts = {
  total: findings.length,
  open: findings.filter((f) => f.status === "open").length,
  inProgress: findings.filter((f) => f.status === "in_progress").length,
  resolved: findings.filter((f) => f.status === "resolved").length
};

  return (
    <main className="analysis-workspace">
      <header className="analysis-workspace-header">
        <div>
          <h2>Guided Analysis Workspace</h2>
          <p>
            Select a registered project, run an available analysis,
            and review its results and history.
          </p>
        </div>
      </header>

      {error && (
        <div className="analysis-workspace-error" role="alert">
          {error}
        </div>
      )}

      <section className="analysis-workspace-panel">
        <h3>1. Select Project</h3>

        <select
          value={projectId}
          onChange={(event) => {
            setProjectId(event.target.value);
            setSelectedSession(null);
          }}
        >
          <option value="">Select a registered project</option>
          {projects.map((project) => (
            <option key={project.id} value={project.id}>
              {project.name}
            </option>
          ))}
        </select>

        {selectedProject?.id && (
          <p className="analysis-workspace-hint">
            Project selected from Project Registry.
          </p>
        )}
      </section>

      <section className="analysis-workspace-panel">
        <h3>2. Available Analysis Services</h3>

        {services.length === 0 ? (
          <p>No analysis services are currently available.</p>
        ) : (
          <div className="analysis-service-list">
            {services.map((service) => (
              <article className="analysis-service-card" key={service.service_id}>
                <div>
                  <h4>{service.name}</h4>
                  <p>{service.description}</p>
                  <span className={`analysis-service-status ${service.status}`}>
                    {service.status}
                  </span>
                </div>

                <button
                  type="button"
                  onClick={startAnalysis}
                  disabled={
                    starting ||
                    !projectId ||
                    service.status !== "ready" ||
                    service.service_id !== "project_understanding"
                  }
                >
                  {starting ? "Starting..." : "Start Analysis"}
                </button>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="analysis-workspace-panel">
        <h3>3. Analysis History</h3>

        {!projectId ? (
          <p>Select a project to view its analysis history.</p>
        ) : sessions.length === 0 ? (
          <p>No analysis sessions have been created for this project yet.</p>
        ) : (
          <div className="analysis-history-list">
            {sessions.map((session) => (
              <button
                type="button"
                className={`analysis-history-item ${
                  selectedSession?.id === session.id ? "selected" : ""
                }`}
                key={session.id}
                onClick={() => loadSessionDetails(session.id)}
              >
                <span>{session.service_id.replaceAll("_", " ")}</span>
                <span className={`analysis-session-status ${session.status}`}>
                  {session.status}
                </span>
                <small>{formatDate(session.created_at)}</small>
              </button>
            ))}
          </div>
        )}
      </section>

      {selectedSession && (
        <section className="analysis-workspace-panel">
          <h3>4. Analysis Details</h3>

          <div className="analysis-session-meta">
            <p><strong>Project:</strong> {selectedSession.project_name}</p>
            <p><strong>Service:</strong> {selectedSession.service_id}</p>
            <p>
              <strong>Status:</strong>{" "}
              <span className={`analysis-session-status ${status}`}>
                {status}
              </span>
            </p>
            <p><strong>Started:</strong> {formatDate(selectedSession.started_at)}</p>
            <p><strong>Completed:</strong> {formatDate(selectedSession.completed_at)}</p>
          </div>

          {status === "pending" || status === "running" ? (
            <p>Analysis is in progress. This section will refresh automatically.</p>
          ) : status === "failed" ? (
            <div className="analysis-workspace-error">
              {selectedSession.error_message || "Analysis failed."}
            </div>
          ) : status === "completed" ? (
            <>
              <h4>Analysis Summary</h4>
              <div className="analysis-result-grid">
                <div>
                  <strong>{projectSummary.scanned_file_count ?? "—"}</strong>
                  <span>Scanned Files</span>
                </div>
                <div>
                  <strong>{serviceDiscovery.compatible_service_count ?? "—"}</strong>
                  <span>Compatible Services</span>
                </div>
                <div>
                  <strong>{serviceDiscovery.ready_service_count ?? "—"}</strong>
                  <span>Ready Services</span>
                </div>
                <div>
                  <strong>{serviceDiscovery.development_required_count ?? "—"}</strong>
                  <span>Development Required</span>
                </div>
              </div>

              {/* Project Profile */}
              <section className="analysis-detail-section">
                <h4>Project Profile</h4>
                <div className="analysis-profile-grid">
                  <p><strong>Project:</strong> {projectSummary.name || "—"}</p>
                  <p><strong>Scan Mode:</strong> {projectSummary.scan_mode || "—"}</p>
                  <p><strong>Directories:</strong> {projectSummary.directory_count ?? "—"}</p>
                  <p className="analysis-full-width">
                    <strong>Languages:</strong>{" "}
                    {(projectSummary.languages || []).join(", ") || "—"}
                  </p>
                  <p className="analysis-full-width">
                    <strong>Frameworks:</strong>{" "}
                    {(projectSummary.detected_frameworks || []).join(", ") || "—"}
                  </p>
                </div>
              </section>

              {/* Architecture */}
              <section className="analysis-detail-section">
                <h4>Architecture Analysis</h4>
                <div className="analysis-architecture-grid">
                  {(architecture.inferred_components || []).map((component, index) => (
                    <article className="analysis-detail-card" key={`${component.name}-${index}`}>
                      <strong>{component.name}</strong>
                      <span>{component.inferred_role || "Component"}</span>
                      <small>{component.ecosystem || "—"}</small>
                      <p>{component.manifest || "Manifest not available"}</p>
                      <p>
                        Frameworks: {(component.frameworks || []).join(", ") || "None detected"}
                      </p>
                    </article>
                  ))}
                </div>
                {architecture.analysis_note && (
                  <p className="analysis-detail-note">{architecture.analysis_note}</p>
                )}
              </section>

              {/* Detected Technologies */}
              <section className="analysis-detail-section">
                <h4>Detected Technologies</h4>
                <div className="analysis-chip-list">
                  {(serviceDiscovery.detected_technologies || []).map((technology) => (
                    <span className="analysis-chip" key={technology}>
                      {technology}
                    </span>
                  ))}
                </div>
              </section>

              {/* Service Discovery */}
              <section className="analysis-detail-section">
                <h4>Service Discovery</h4>
                <div className="analysis-service-table">
                  {(serviceDiscovery.compatible_services || []).map((service) => (
                    <article className="analysis-discovered-service" key={service.id}>
                      <div>
                        <strong>{service.name}</strong>
                        <p>{service.description}</p>
                        {service.missing_prerequisites?.length > 0 && (
                          <small>
                            Missing prerequisites: {service.missing_prerequisites.join(", ")}
                          </small>
                        )}
                      </div>
                      <div className="analysis-service-labels">
                        <span className={`analysis-session-status ${service.availability_status === "ready" ? "completed" : "pending"}`}>
                          {service.availability_status?.replaceAll("_", " ") || "unknown"}
                        </span>
                        <small>{service.implementation_status?.replaceAll("_", " ")}</small>
                      </div>
                    </article>
                  ))}
                </div>
              </section>

              {/* Dependency Health */}
              <section className="analysis-detail-section">
                <h4>Dependency Health</h4>
                <div className="analysis-result-grid">
                  <div>
                    <strong>{versionAnalysis.total_packages ?? "—"}</strong>
                    <span>Total Packages</span>
                  </div>
                  <div>
                    <strong>{versionAnalysis.match_count ?? "—"}</strong>
                    <span>Version Matches</span>
                  </div>
                  <div>
                    <strong>{versionAnalysis.mismatch_count ?? "—"}</strong>
                    <span>Version Mismatches</span>
                  </div>
                  <div>
                    <strong>{versionAnalysis.missing_count ?? "—"}</strong>
                    <span>Missing Packages</span>
                  </div>
                </div>

                <div className="analysis-dependency-list">
                  {(versionAnalysis.results || []).map((item, index) => (
                    <article key={`${item.component}-${item.package}-${index}`}>
                      <div>
                        <strong>{item.package}</strong>
                        <small>{item.component} · {item.manifest}</small>
                      </div>
                      <span className={`analysis-session-status ${item.status === "match" ? "completed" : "failed"}`}>
                        {item.status}
                      </span>
                      <p>{item.message}</p>
                    </article>
                  ))}
                </div>

                {Array.isArray(dependency.lockfile_findings) &&
                dependency.lockfile_findings.length > 0 && (
                    <div className="analysis-lockfile-findings">
                    <strong>Lockfile Findings</strong>

                    {dependency.lockfile_findings.map((finding, index) => (
                        <div className="analysis-detail-note" key={`${finding.component}-${index}`}>
                        <p><strong>Component:</strong> {finding.component}</p>
                        <p><strong>Manifest:</strong> {finding.manifest}</p>
                        <p><strong>Status:</strong> {finding.status}</p>
                        <p>{finding.message}</p>
                        </div>
                    ))}
                    </div>
                )}
              </section>

              {/* Risk Analysis */}
              <section className="analysis-detail-section">
                <h4>Component Risk Analysis</h4>
                <div className="analysis-result-grid">
                  <div>
                    <strong>{riskAnalysis.high_risk_count ?? "—"}</strong>
                    <span>High Risk</span>
                  </div>
                  <div>
                    <strong>{riskAnalysis.medium_risk_count ?? "—"}</strong>
                    <span>Medium Risk</span>
                  </div>
                  <div>
                    <strong>{riskAnalysis.low_risk_count ?? "—"}</strong>
                    <span>Low Risk</span>
                  </div>
                  <div>
                    <strong>{riskAnalysis.healthy_count ?? "—"}</strong>
                    <span>Healthy</span>
                  </div>
                </div>

                <div className="analysis-risk-list">
                  {(riskAnalysis.components || []).map((component) => (
                    <article key={component.component}>
                      <div>
                        <strong>{component.component}</strong>
                        <small>{component.manifest}</small>
                      </div>
                      <span className={`analysis-session-status ${
                        component.risk_level === "healthy" || component.risk_level === "low"
                          ? "completed"
                          : component.risk_level === "medium"
                            ? "pending"
                            : "failed"
                      }`}>
                        {component.risk_level}
                      </span>

                      {(component.findings || []).map((finding, index) => (
                        <div className="analysis-risk-finding" key={`${finding.category}-${index}`}>
                          <strong>{finding.category?.replaceAll("_", " ")}</strong>
                          <p>{finding.message}</p>
                          <p><strong>Recommendation:</strong> {finding.recommendation}</p>
                        </div>
                      ))}
                    </article>
                  ))}
                </div>
              </section>
                  
              {/* Findings Management */}
              <section className="analysis-detail-section">
                <h4>Findings Management</h4>

                <p>
                  Track technical findings and manage their remediation
                  without changing the original risk assessment.
                </p>

                {findingsError && (
                  <div className="analysis-workspace-error" role="alert">
                    {findingsError}
                  </div>
                )}

                {findingsLoading ? (
                  <p>Loading findings...</p>
                ) : (
                  <>
                    <div className="analysis-result-grid">
                      <div>
                        <strong>{findingCounts.total}</strong>
                        <span>Total Findings</span>
                      </div>
                      <div>
                        <strong>{findingCounts.open}</strong>
                        <span>Open</span>
                      </div>
                      <div>
                        <strong>{findingCounts.inProgress}</strong>
                        <span>In Progress</span>
                      </div>
                      <div>
                        <strong>{findingCounts.resolved}</strong>
                        <span>Resolved</span>
                      </div>
                    </div>

                    <div className="analysis-finding-filters">
                      <label>
                        Severity
                        <select
                          value={severityFilter}
                          onChange={(event) =>
                            setSeverityFilter(event.target.value)
                          }
                        >
                          <option value="all">All Severities</option>
                          <option value="high">High</option>
                          <option value="medium">Medium</option>
                          <option value="low">Low</option>
                        </select>
                      </label>

                      <label>
                        Remediation Status
                        <select
                          value={findingStatusFilter}
                          onChange={(event) =>
                            setFindingStatusFilter(event.target.value)
                          }
                        >
                          <option value="all">All Statuses</option>
                          <option value="open">Open</option>
                          <option value="in_progress">In Progress</option>
                          <option value="resolved">Resolved</option>
                        </select>
                      </label>
                    </div>

                    {filteredFindings.length === 0 ? (
                      <div className="analysis-detail-note">
                        No findings match the selected filters.
                      </div>
                    ) : (
                      <div className="analysis-findings-list">
                        {filteredFindings.map((finding) => (
                          <article
                            className="analysis-finding-card"
                            key={finding.id}
                          >
                            <div className="analysis-finding-header">
                              <div>
                                <h5>
                                  {finding.category.replaceAll("_", " ")}
                                </h5>
                                <small>
                                  Finding #{finding.id}
                                </small>
                              </div>

                              <span
                                className={`analysis-severity-badge ${finding.severity}`}
                              >
                                {finding.severity}
                              </span>
                            </div>

                            <p>{finding.message}</p>

                            <div className="analysis-finding-meta">
                              <span>
                                <strong>Component:</strong>{" "}
                                {finding.component || "N/A"}
                              </span>

                              <span>
                                <strong>Manifest:</strong>{" "}
                                {finding.manifest || "N/A"}
                              </span>

                              {finding.package && (
                                <span>
                                  <strong>Package:</strong>{" "}
                                  {finding.package}
                                </span>
                              )}
                            </div>

                            {finding.recommendation && (
                              <div className="analysis-finding-recommendation">
                                <strong>Recommended Action</strong>
                                <p>{finding.recommendation}</p>
                              </div>
                            )}

                            <div className="analysis-finding-footer">
                              <label>
                                Remediation Status

                                <select
                                  value={finding.status}
                                  disabled={
                                    updatingFindingId === finding.id
                                  }
                                  onChange={(event) =>
                                    updateFindingStatus(
                                      finding.id,
                                      event.target.value
                                    )
                                  }
                                >
                                  <option value="open">Open</option>
                                  <option value="in_progress">
                                    In Progress
                                  </option>
                                  <option value="resolved">Resolved</option>
                                </select>
                              </label>

                              {updatingFindingId === finding.id && (
                                <small>Updating...</small>
                              )}
                            </div>
                                                        <div className="analysis-history-section">
                              <button
                                type="button"
                                className="analysis-history-toggle"
                                onClick={() => {
                                  const isExpanded =
                                    Boolean(expandedHistory[finding.id]);

                                  setExpandedHistory((previous) => ({
                                    ...previous,
                                    [finding.id]: !isExpanded
                                  }));

                                  if (!isExpanded) {
                                    loadFindingHistory(finding.id);
                                  }
                                }}
                              >
                                {expandedHistory[finding.id]
                                  ? "Hide Remediation History"
                                  : "View Remediation History"}
                              </button>

                              {expandedHistory[finding.id] && (
                                <div className="analysis-history-content">
                                  {historyLoadingId === finding.id ? (
                                    <p>Loading history...</p>
                                  ) : historyError ? (
                                    <p className="analysis-history-error">
                                      {historyError}
                                    </p>
                                  ) : (
                                    <>
                                      {(findingHistory[finding.id] || [])
                                        .length === 0 ? (
                                        <p>No remediation history available.</p>
                                      ) : (
                                        <div className="analysis-history-list">
                                          {(findingHistory[finding.id] || []).map(
                                            (entry) => (
                                              <div
                                                className="analysis-history-item"
                                                key={entry.id}
                                              >
                                                <strong>
                                                  {entry.previous_status
                                                    .replaceAll("_", " ")}
                                                  {" → "}
                                                  {entry.new_status.replaceAll(
                                                    "_",
                                                    " "
                                                  )}
                                                </strong>

                                                <small>
                                                  {new Date(
                                                    entry.changed_at
                                                  ).toLocaleString()}
                                                </small>

                                                <small>
                                                  Changed by:{" "}
                                                  {entry.changed_by || "Not available"}
                                                </small>
                                              </div>
                                            )
                                          )}
                                        </div>
                                      )}
                                    </>
                                  )}
                                </div>
                              )}
                            </div>
                          </article>
                        ))}
                      </div>
                    )}
                  </>
                )}
              </section>

              <details className="analysis-raw-result">
                <summary>View complete analysis result</summary>
                <pre>{JSON.stringify(result, null, 2)}</pre>
              </details>
            </>
          ) : null}
        </section>
      )}
    </main>
  );
}

export default GuidedAnalysisWorkspace;
