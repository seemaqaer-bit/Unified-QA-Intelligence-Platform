
import React, { useCallback, useEffect, useState } from "react";
import "./ProjectRegistry.css";

const API_URL = "http://127.0.0.1:8000";

function ProjectRegistry({ onNavigateToService }) {
  const [projectPath, setProjectPath] = useState(
    "D:\\unified-qa-platform"
  );

  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(false);
  const [registering, setRegistering] = useState(false);
  const [scanningId, setScanningId] = useState(null);
  const [understandingRunningId, setUnderstandingRunningId] = useState(null);
  const [understandingData, setUnderstandingData] = useState(null);
  // Guided Project Workflow
  const [workflow, setWorkflow] = useState(null);
  const [workflowLoading, setWorkflowLoading] = useState(false);
  const [workflowAction, setWorkflowAction] = useState("");
  const scanStep = workflow?.steps?.find(
  (step) => step.step_name === "scanning"
  );

  const scanReport = scanStep?.output?.report;
  const understandingStep = workflow?.steps?.find(
  (step) => step.step_name === "understanding"
  );

  const understandingReport = understandingStep?.output?.report;

  const projectSummary = understandingReport?.project_summary;
  const architectureAnalysis = understandingReport?.architecture_analysis;
  const dependencyAnalysis = understandingReport?.dependency_analysis;
  const sourceArchitecture = understandingReport?.source_architecture_analysis;
  const serviceDiscovery = understandingReport?.service_discovery;
  const dependencyRisk = dependencyAnalysis?.risk_analysis;

  const [selectedProject, setSelectedProject] = useState(null);
  const [scanHistory, setScanHistory] = useState([]);
  const [selectedReport, setSelectedReport] = useState(null);
  const [baselineScanId, setBaselineScanId] = useState("");
    const [targetScanId, setTargetScanId] = useState("");
    const [comparison, setComparison] = useState(null);
    const [comparing, setComparing] = useState(false);

  const [message, setMessage] = useState("");
  const [messageType, setMessageType] = useState("success");

  const showMessage = (text, type = "success") => {
    setMessage(text);
    setMessageType(type);
  };

  const apiRequest = async (url, options = {}) => {
    const response = await fetch(`${API_URL}${url}`, {
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {})
      },
      ...options
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(
        data.detail || data.message || `Request failed (${response.status})`
      );
    }

    return data;
  };

  const loadProjects = useCallback(async () => {
    setLoading(true);

    try {
      const data = await apiRequest("/api/projects");

      setProjects(
        Array.isArray(data.projects) ? data.projects : []
      );
    } catch (error) {
      showMessage(error.message, "error");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);


  const createAndStartWorkflow = async (event) => {
    event.preventDefault();

    if (!projectPath.trim()) {
      showMessage("Please enter a project directory path.", "error");
      return;
    }

    setWorkflowLoading(true);
    setWorkflowAction("Starting workflow");

    try {
      const createResponse = await apiRequest(
        "/api/project-workflows",
        {
          method: "POST",
          body: JSON.stringify({
            project_path: projectPath.trim(),
            metadata: {}
          })
        }
      );

      const createdWorkflow = createResponse.workflow;
      setWorkflow(createdWorkflow);

      const startResponse = await apiRequest(
        `/api/project-workflows/${createdWorkflow.id}/start`,
        {
          method: "POST"
        }
      );

      setWorkflow(startResponse.workflow);

      if (startResponse.workflow.status === "completed") {
        showMessage(
          "Project workflow completed successfully.",
          "success"
        );
        await loadProjects();
      } else {
        showMessage(
          startResponse.workflow.error_message ||
            "Workflow stopped. You can review the failed step and resume.",
          "error"
        );
      }
    } catch (error) {
      showMessage(error.message, "error");
    } finally {
      setWorkflowLoading(false);
      setWorkflowAction("");
    }
  };

  const refreshWorkflow = async () => {
    if (!workflow?.id) return;

    setWorkflowLoading(true);
    setWorkflowAction("Refreshing workflow");

    try {
      const result = await apiRequest(
        `/api/project-workflows/${workflow.id}`
      );

      setWorkflow(result);
    } catch (error) {
      showMessage(error.message, "error");
    } finally {
      setWorkflowLoading(false);
      setWorkflowAction("");
    }
  };

  const resumeWorkflow = async () => {
    if (!workflow?.id) return;

    setWorkflowLoading(true);
    setWorkflowAction("Resuming workflow");

    try {
      const result = await apiRequest(
        `/api/project-workflows/${workflow.id}/resume`,
        {
          method: "POST"
        }
      );

      setWorkflow(result.workflow);

      if (result.workflow.status === "completed") {
        showMessage(
          "Project workflow completed successfully.",
          "success"
        );
        await loadProjects();
      } else {
        showMessage(
          result.workflow.error_message ||
            "Workflow is still incomplete.",
          "error"
        );
      }
    } catch (error) {
      showMessage(error.message, "error");
    } finally {
      setWorkflowLoading(false);
      setWorkflowAction("");
    }
  };

  const registerProject = async (event) => {
    event.preventDefault();

    if (!projectPath.trim()) {
      showMessage("Please enter a project directory path.", "error");
      return;
    }

    setRegistering(true);
    setMessage("");

    try {
      const data = await apiRequest("/api/projects", {
        method: "POST",
        body: JSON.stringify({
          project_path: projectPath.trim(),
          metadata: {}
        })
      });

      showMessage(
        `Project "${data.name || projectPath}" registered successfully.`
      );

      setProjectPath("");
      await loadProjects();
    } catch (error) {
      showMessage(error.message, "error");
    } finally {
      setRegistering(false);
    }
  };

  const runProjectScan = async (project) => {
    setScanningId(project.id);
    setMessage("");
    setSelectedProject(project);
    setSelectedReport(null);

    try {
      const data = await apiRequest(
        `/api/projects/${project.id}/scan`,
        { method: "POST" }
      );

      setSelectedReport(data.report || null);

      showMessage(
        data.message || "Project scan completed successfully."
      );

      await loadProjects();
      await loadScanHistory(project);
    } catch (error) {
      showMessage(error.message, "error");
    } finally {
      setScanningId(null);
    }
  };

  const runProjectUnderstanding = async (project) => {
  setUnderstandingRunningId(project.id);
  setUnderstandingData(null);
  setSelectedProject(project);
  setMessage("");

  try {
    const data = await apiRequest(
      `/api/projects/${project.id}/understand`,
      { method: "POST" }
    );

    setUnderstandingData(data);

    showMessage(
      data.message || "Project understanding completed successfully."
    );

    await loadProjects();
    await loadScanHistory(project);

  } catch (error) {
    showMessage(error.message, "error");
  } finally {
    setUnderstandingRunningId(null);
  }
  };

 const loadScanHistory = async (project) => {
  setSelectedProject(project);
  setSelectedReport(null);
  setScanHistory([]);
  setComparison(null);
  setBaselineScanId("");
  setTargetScanId("");

  try {
    const data = await apiRequest(
      `/api/projects/${project.id}/scans`
    );

    const scans = Array.isArray(data.scans) ? data.scans : [];

    setScanHistory(scans);

    // API returns newest scans first.
        if (scans.length >= 2) {
        setBaselineScanId(String(scans[1].id));
        setTargetScanId(String(scans[0].id));
        }
    } catch (error) {
        showMessage(error.message, "error");
    }
    };

  const viewCompleteReport = async (scanId) => {
    try {
      const data = await apiRequest(
        `/api/projects/scans/${scanId}`
      );

      setSelectedReport(data.report || {});
      showMessage(`Scan report #${scanId} loaded.`);
    } catch (error) {
      showMessage(error.message, "error");
    }
  };

  const compareScans = async () => {
    if (!baselineScanId || !targetScanId) {
        showMessage("Please select both scans.", "error");
        return;
    }

    if (baselineScanId === targetScanId) {
        showMessage("Please select two different scans.", "error");
        return;
    }

    setComparing(true);
    setComparison(null);

    try {
        const data = await apiRequest(
        `/api/projects/scans/compare?baseline_scan_id=${encodeURIComponent(baselineScanId)}&target_scan_id=${encodeURIComponent(targetScanId)}`
        );

        setComparison(data);
        showMessage("Scan comparison completed successfully.");
    } catch (error) {
        showMessage(error.message, "error");
    } finally {
        setComparing(false);
    }
    };
  const formatDate = (value) => {
    if (!value) return "Not available";

    const date = new Date(value);

    return Number.isNaN(date.getTime())
      ? value
      : date.toLocaleString();
  };

  const getScanCount = (report) => {
    return (
      report?.scanned_file_count ??
      report?.total_files ??
      report?.file_count ??
      0
    );
  };

  const getDirectoryCount = (report) => {
    return (
      report?.scanned_directory_count ??
      report?.total_directories ??
      report?.directory_count ??
      report?.total_dirs ??
      0
    );
  };

  const getWarnings = (report) => {
    return Array.isArray(report?.warnings)
      ? report.warnings
      : [];
  };

  const getArray = (value) => {
    return Array.isArray(value) ? value : [];
  };

  return (
    <section className="project-registry">

      <div className="registry-header">
        <div>
          <h2>Project Registry</h2>
          <p>
            Register projects, scan their structure and review
            project scan reports.
          </p>
        </div>

        <button
          type="button"
          className="registry-refresh-btn"
          onClick={loadProjects}
          disabled={loading}
        >
          {loading ? "Refreshing..." : "Refresh Projects"}
        </button>
      </div>

      {message && (
        <div className={`registry-message ${messageType}`}>
          {message}
        </div>
      )}

      {/* REGISTER PROJECT */}

      <div className="registry-card">
        <h3>Register New Project</h3>

        <form onSubmit={registerProject}>
          <label htmlFor="registry-project-path">
            Project Directory Path
          </label>

          <div className="registry-form-row">
            <input
              id="registry-project-path"
              type="text"
              value={projectPath}
              onChange={(event) =>
                setProjectPath(event.target.value)
              }
              placeholder="Example: D:\my-project"
            />

            <button
              type="submit"
              disabled={registering}
            >
              {registering ? "Registering..." : "Register Project"}
            </button>
          </div>

          <small>
            Enter the absolute path of an existing project directory.
          </small>
        </form>
      </div>
      

      {/* GUIDED PROJECT WORKFLOW */}

      <div className="registry-card workflow-card">
        <div className="registry-section-heading">
          <div>
            <h3>Guided Project Workflow</h3>
            <p>
              Register or reuse a project, scan its structure,
              and generate a project understanding report.
            </p>
          </div>

          <span className={`workflow-status ${
            workflow?.status || "pending"
          }`}>
            {workflow?.status || "Not Started"}
          </span>
        </div>

        <button
          type="button"
          className="workflow-start-button"
          onClick={createAndStartWorkflow}
          disabled={workflowLoading || !projectPath.trim()}
        >
          {workflowLoading && workflowAction === "Starting workflow"
            ? "Starting..."
            : "Start Project Workflow"}
        </button>

        {workflow && (
          <div className="workflow-progress">
            <div className="workflow-details">
              <p>
                <strong>Workflow ID:</strong> {workflow.id}
              </p>
              <p>
                <strong>Project Path:</strong> {workflow.project_path}
              </p>
              <p>
                <strong>Current Step:</strong>{" "}
                {
                  workflow.status === "completed"
                    ? "Completed"
                    : workflow.current_step || "Pending"
                }
              </p>
            </div>

            <h4>Workflow Steps</h4>

            <div className="workflow-steps">
              {workflow.steps?.map((step) => (
                <div
                  className="workflow-step"
                  key={step.step_name}
                >
                  <div>
                    <strong>
                      {step.step_name.replaceAll("_", " ")}
                    </strong>
                    {step.error_message && (
                      <p className="workflow-error">
                        {step.error_message}
                      </p>
                    )}
                  </div>

                  <span className={`workflow-status ${step.status}`}>
                    {step.status}
                  </span>
                </div>
              ))}
            </div>
                          {scanReport && (
              <section className="workflow-report">
                <div className="workflow-report-heading">
                  <h4>Scan Summary</h4>
                  <span className="workflow-report-mode">
                    {scanReport.scan_mode || "Scan"}
                  </span>
                </div>

                <p className="workflow-report-project">
                  <strong>
                    {scanReport.project_name || "Project"}
                  </strong>
                  <span>{scanReport.project_path}</span>
                </p>

                <div className="workflow-report-stats">
                  <div className="workflow-report-stat">
                    <strong>{scanReport.scanned_file_count ?? 0}</strong>
                    <span>Files Scanned</span>
                  </div>

                  <div className="workflow-report-stat">
                    <strong>{scanReport.directory_count ?? 0}</strong>
                    <span>Directories</span>
                  </div>

                  <div className="workflow-report-stat">
                    <strong>{scanReport.skipped_file_count ?? 0}</strong>
                    <span>Files Skipped</span>
                  </div>

                  <div className="workflow-report-stat">
                    <strong>{scanReport.file_inventory_count ?? 0}</strong>
                    <span>Inventory Items</span>
                  </div>
                </div>

                <div className="workflow-report-list">
                  <strong>Detected Languages</strong>
                  <div className="workflow-report-tags">
                    {(scanReport.languages || []).length > 0
                      ? scanReport.languages.map((language) => (
                          <span key={language}>{language}</span>
                        ))
                      : <span>None detected</span>}
                  </div>
                </div>

                <div className="workflow-report-list">
                  <strong>Dependency Manifests</strong>
                  <div className="workflow-report-tags">
                    {(scanReport.dependency_manifests || []).length > 0
                      ? scanReport.dependency_manifests.map((manifest) => (
                          <span key={manifest}>{manifest}</span>
                        ))
                      : <span>None detected</span>}
                  </div>
                </div>

                <div className="workflow-report-warnings">
                  <strong>Scan Warnings:</strong>{" "}
                  {(scanReport.warnings || []).length}
                  {(scanReport.warnings || []).length === 0 && (
                    <span> — No warnings reported</span>
                  )}
                </div>
              </section>
            )}
                        {understandingReport && (
              <section className="workflow-report understanding-report">
                <div className="workflow-report-heading">
                  <h4>Understanding Summary</h4>
                  <span className="workflow-report-mode">
                    {understandingStep?.output?.analysis_status || "completed"}
                  </span>
                </div>

                {/* Project Overview */}
                <div className="understanding-section">
                  <h5>Project Overview</h5>

                  <p className="workflow-report-project">
                    <strong>{projectSummary?.name || "Project"}</strong>
                    <span>{projectSummary?.path || workflow.project_path}</span>
                  </p>

                  <div className="workflow-report-tags">
                    {(projectSummary?.detected_frameworks || []).map(
                      (framework) => (
                        <span key={framework}>{framework}</span>
                      )
                    )}
                  </div>
                </div>

                {/* Architecture */}
                <div className="understanding-section">
                  <h5>Architecture Overview</h5>

                  <div className="workflow-report-stats">
                    <div className="workflow-report-stat">
                      <strong>
                        {(sourceArchitecture?.detected_architecture_layers || []).length}
                      </strong>
                      <span>Architecture Layers</span>
                    </div>

                    <div className="workflow-report-stat">
                      <strong>
                        {(architectureAnalysis?.inferred_components || []).length}
                      </strong>
                      <span>Inferred Components</span>
                    </div>

                    <div className="workflow-report-stat">
                      <strong>{sourceArchitecture?.scanned_file_count ?? 0}</strong>
                      <span>Files Analyzed</span>
                    </div>
                  </div>

                  <div className="workflow-report-tags">
                    {(sourceArchitecture?.detected_architecture_layers || []).map(
                      (layer) => (
                        <span key={layer}>{layer.replaceAll("_", " ")}</span>
                      )
                    )}
                  </div>
                </div>
                <div className="understanding-component-list">
                  {(architectureAnalysis?.inferred_components || []).map(
                    (component) => (
                      <div
                        className="understanding-component"
                        key={`${component.name}-${component.manifest}`}
                      >
                        <div className="understanding-component-header">
                          <strong>{component.name}</strong>
                          <span>{component.inferred_role?.replaceAll("_", " ") || "Component"}</span>
                        </div>

                        <div className="understanding-component-details">
                          <p>
                            <strong>Technology:</strong>{" "}
                            {component.ecosystem || "Not detected"}
                          </p>
                          <p>
                            <strong>Manifest:</strong>{" "}
                            {component.manifest || "Not available"}
                          </p>
                          {component.frameworks?.length > 0 && (
                            <p>
                              <strong>Frameworks:</strong>{" "}
                              {component.frameworks.join(", ")}
                            </p>
                          )}
                        </div>
                      </div>
                    )
                  )}
                </div>
                {/* Dependency Health */}
                <div className="understanding-section">
                  <h5>Dependency Health</h5>

                  <div className="workflow-report-stats">
                    <div className="workflow-report-stat">
                      <strong>{dependencyRisk?.healthy_count ?? 0}</strong>
                      <span>Healthy</span>
                    </div>

                    <div className="workflow-report-stat">
                      <strong>{dependencyRisk?.low_risk_count ?? 0}</strong>
                      <span>Low Risk</span>
                    </div>

                    <div className="workflow-report-stat">
                      <strong>{dependencyRisk?.medium_risk_count ?? 0}</strong>
                      <span>Medium Risk</span>
                    </div>

                    <div className="workflow-report-stat">
                      <strong>{dependencyRisk?.high_risk_count ?? 0}</strong>
                      <span>High Risk</span>
                    </div>
                  </div>

                  {(() => {
                      const lockfileFinding = (dependencyRisk?.components || [])
                        .flatMap((component) => component.findings || [])
                        .find((finding) => finding.category === "missing_lockfile");

                      return (
                        <p className="understanding-finding">
                          <strong>Lockfile:</strong>{" "}
                          {lockfileFinding
                            ? lockfileFinding.message
                            : "No missing lockfile findings reported."}
                        </p>
                      );
                    })()}

                  <div className="understanding-dependency-list">
                    {(dependencyRisk?.components || []).map((component) => (
                      <div
                        className="understanding-dependency"
                        key={component.component}
                      >
                        <div className="understanding-dependency-header">
                          <strong>{component.component}</strong>

                          <span className={`dependency-risk-badge ${String(
                            component.risk_level || "unknown"
                          ).toLowerCase()}`}>
                            {component.risk_level || "Unknown"}
                          </span>
                        </div>

                        <div className="understanding-dependency-meta">
                          <span>Risk score: {component.risk_score ?? "N/A"}</span>
                          <span>Findings: {component.finding_count ?? 0}</span>
                        </div>

                        {(component.findings || []).map((finding, index) => (
                          <div
                            className="understanding-dependency-finding"
                            key={`${component.component}-${index}`}
                          >
                            <strong>{finding.category || "Finding"}</strong>
                            <p>{finding.message}</p>

                            {finding.recommendation && (
                              <p>
                                <strong>Recommendation:</strong>{" "}
                                {finding.recommendation}
                              </p>
                            )}
                          </div>
                        ))}
                      </div>
                    ))}
                  </div>
                </div>

                {/* Service Readiness */}
                <div className="understanding-section">
                  <h5>Service Readiness</h5>

                  <div className="workflow-report-stats">
                    <div className="workflow-report-stat">
                      <strong>{serviceDiscovery?.compatible_service_count ?? 0}</strong>
                      <span>Compatible</span>
                    </div>

                    <div className="workflow-report-stat">
                      <strong>{serviceDiscovery?.ready_service_count ?? 0}</strong>
                      <span>Ready</span>
                    </div>

                    <div className="workflow-report-stat">
                      <strong>{serviceDiscovery?.development_required_count ?? 0}</strong>
                      <span>Development Required</span>
                    </div>

                    <div className="workflow-report-stat">
                      <strong>{serviceDiscovery?.unavailable_service_count ?? 0}</strong>
                      <span>Unavailable</span>
                    </div>
                  </div>

                  <div className="understanding-services">
                    {(serviceDiscovery?.compatible_services || []).map(
                      (service) => (
                        <div className="understanding-service" key={service.id}>
                          <div>
                            <strong>{service.name}</strong>
                            <p>{service.description}</p>
                          </div>

                          <span className="understanding-service-status">
                            {String(
                              service.implementation_status ||
                              service.availability_status ||
                              service.compatibility ||
                              "Detected"
                            ).replaceAll("_", " ")}
                          </span>
                        </div>
                      )
                    )}
                  </div>
                </div>

                {/* Warnings */}
                <div className="workflow-report-warnings">
                  <strong>Understanding Warnings:</strong>{" "}
                  {(understandingReport.warnings || []).length}
                  {(understandingReport.warnings || []).length === 0 && (
                    <span> — No report warnings</span>
                  )}
                </div>
              </section>
            )}
            {workflow.error_message && (
              <p className="workflow-error">
                {workflow.error_message}
              </p>
            )}

            <div className="workflow-actions">
              <button
                type="button"
                onClick={refreshWorkflow}
                disabled={workflowLoading}
              >
                Refresh Status
              </button>

              {workflow.status !== "completed" && (
                <button
                  type="button"
                  onClick={resumeWorkflow}
                  disabled={workflowLoading}
                >
                  {workflowLoading && workflowAction === "Resuming workflow"
                    ? "Resuming..."
                    : "Resume Workflow"}
                </button>
              )}
            </div>
          </div>
        )}

        {workflowLoading && (
          <p className="registry-empty">{workflowAction}...</p>
        )}
      </div>


      {/* REGISTERED PROJECTS */}

      <div className="registry-card">

        <div className="registry-section-heading">
          <div>
            <h3>Registered Projects</h3>
            <p>Projects available in your registry.</p>
          </div>

          <span>
            Total Projects: {projects.length}
          </span>
        </div>

        {loading ? (
          <p className="registry-empty">Loading projects...</p>
        ) : projects.length === 0 ? (
          <p className="registry-empty">
            No projects registered yet. Register a project to get started.
          </p>
        ) : (
          <div className="registry-table-wrapper">
            <table className="registry-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Project Name</th>
                  <th>Project Path</th>
                  <th>Status</th>
                  <th>Last Scanned</th>
                  <th>Actions</th>
                </tr>
              </thead>

              <tbody>
                {projects.map((project) => (
                  <tr key={project.id}>
                    <td>{project.id}</td>

                    <td>
                      <strong>{project.name}</strong>
                    </td>

                    <td className="registry-path">
                      {project.root_path}
                    </td>

                    <td>
                      <span className="registry-status">
                        {project.status || "active"}
                      </span>
                    </td>

                    <td>
                      {formatDate(project.last_scanned_at)}
                    </td>

                    <td>
                      <div className="registry-actions">
                        <button
                          type="button"
                          className="scan-button"
                          onClick={() => runProjectScan(project)}
                          disabled={scanningId !== null}
                        >
                          {scanningId === project.id
                            ? "Scanning..."
                            : "Scan"}
                        </button>

                        <button
                          type="button"
                          onClick={() => loadScanHistory(project)}
                        >
                          History
                        </button>
                        <button
                          type="button"
                          onClick={() => runProjectUnderstanding(project)}
                          disabled={understandingRunningId !== null || scanningId !== null}
                        >
                          {understandingRunningId === project.id
                            ? "Understanding..."
                            : "Understand"}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* SCAN HISTORY */}

      {selectedProject && (
        <div className="registry-card">

          <div className="registry-section-heading">
            <div>
              <h3>Scan History</h3>
              <p>
                Project: {selectedProject.name}
              </p>
            </div>

            <span>
              Total Scans: {scanHistory.length}
            </span>
          </div>

          {scanHistory.length === 0 ? (
            <p className="registry-empty">
              No scan history available for this project.
            </p>
          ) : (
            <div className="registry-table-wrapper">
              <table className="registry-table">
                <thead>
                  <tr>
                    <th>Scan ID</th>
                    <th>Status</th>
                    <th>Scanned Files</th>
                    <th>Warnings</th>
                    <th>Scan Date</th>
                    <th>Action</th>
                  </tr>
                </thead>

                <tbody>
                  {scanHistory.map((scan) => (
                    <tr key={scan.id}>
                      <td>{scan.id}</td>
                      <td>{scan.scan_status}</td>
                      <td>{scan.scanned_file_count}</td>
                      <td>{scan.warning_count}</td>
                      <td>{formatDate(scan.created_at)}</td>
                      <td>
                        <button
                          type="button"
                          onClick={() => viewCompleteReport(scan.id)}
                        >
                          View Report
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
      {/* SCAN COMPARISON */}

        {scanHistory.length >= 2 && (
        <div className="scan-detail-section">

            <h4>Compare Project Scans</h4>

            <p>
            Compare two saved scans to identify changes in project structure.
            </p>

            <div className="comparison-controls">

            <div>
                <label htmlFor="baseline-scan">
                Baseline Scan
                </label>

                <select
                id="baseline-scan"
                value={baselineScanId}
                onChange={(event) => {
                    setBaselineScanId(event.target.value);
                    setComparison(null);
                }}
                >
                {scanHistory.map((scan) => (
                    <option key={scan.id} value={String(scan.id)}>
                    Scan #{scan.id} - {formatDate(scan.created_at)}
                    </option>
                ))}
                </select>
            </div>

            <div>
                <label htmlFor="target-scan">
                Target Scan
                </label>

                <select
                id="target-scan"
                value={targetScanId}
                onChange={(event) => {
                    setTargetScanId(event.target.value);
                    setComparison(null);
                }}
                >
                {scanHistory.map((scan) => (
                    <option key={scan.id} value={String(scan.id)}>
                    Scan #{scan.id} - {formatDate(scan.created_at)}
                    </option>
                ))}
                </select>
            </div>

            <button
                type="button"
                onClick={compareScans}
                disabled={
                comparing ||
                !baselineScanId ||
                !targetScanId ||
                baselineScanId === targetScanId
                }
            >
                {comparing ? "Comparing..." : "Compare Scans"}
            </button>

            </div>

            {comparison && (
            <div className="comparison-results">

                <h4>
                Comparison Results: Scan #{comparison.baseline_scan.id}
                {" → "}
                Scan #{comparison.target_scan.id}
                </h4>

                <div className="scan-overview-grid">

                {Object.entries(comparison.summary).map(([key, metric]) => {
                    if (!metric || typeof metric !== "object" ||
                        !("before" in metric)) {
                    return null;
                    }

                    return (
                    <div className="scan-metric" key={key}>
                        <span>
                        {key.replaceAll("_", " ").replace(/\b\w/g, c => c.toUpperCase())}
                        </span>

                        <strong>
                        {metric.before} → {metric.after}
                        </strong>

                        <small className={
                        metric.change > 0
                            ? "comparison-positive"
                            : metric.change < 0
                            ? "comparison-negative"
                            : ""
                        }>
                        Change: {metric.change > 0 ? "+" : ""}
                        {metric.change}
                        </small>
                    </div>
                    );
                })}

                </div>

                <h4>Detailed Changes</h4>


                {Object.entries(comparison.changes)
                .filter(([key]) => key !== "files")
                .map(([key, details]) => (
                    <div className="comparison-change-section" key={key}>
                    <h5>{key.replaceAll("_", " ").toUpperCase()}</h5>

                    <p>
                        Before: {details.before_count} | After: {details.after_count}
                    </p>

                    <div>
                        <strong>Added:</strong>
                        {details.added.length > 0 ? (
                        <ul>
                            {details.added.map((item, index) => (
                            <li key={index}>
                                {typeof item === "string" ? item : JSON.stringify(item)}
                            </li>
                            ))}
                        </ul>
                        ) : <p>No additions.</p>}
                    </div>

                    <div>
                        <strong>Removed:</strong>
                        {details.removed.length > 0 ? (
                        <ul>
                            {details.removed.map((item, index) => (
                            <li key={index}>
                                {typeof item === "string" ? item : JSON.stringify(item)}
                            </li>
                            ))}
                        </ul>
                        ) : <p>No removals.</p>}
                    </div>
                    </div>
                ))}

                {comparison.changes.files && (
                <div className="comparison-change-section file-comparison-section">
                    <h5>FILE-LEVEL CHANGES</h5>

                    {!comparison.changes.files.available ? (
                    <p>File inventory is unavailable for one or both selected scans.</p>
                    ) : (
                    <>
                        <div className="scan-overview-grid">
                        <div className="scan-metric">
                            <span>Added</span>
                            <strong>{comparison.changes.files.added_count}</strong>
                        </div>
                        <div className="scan-metric">
                            <span>Removed</span>
                            <strong>{comparison.changes.files.removed_count}</strong>
                        </div>
                        <div className="scan-metric">
                            <span>Modified</span>
                            <strong>{comparison.changes.files.modified_count}</strong>
                        </div>
                        <div className="scan-metric">
                            <span>Unchanged</span>
                            <strong>{comparison.changes.files.unchanged_count}</strong>
                        </div>

                        <div className="scan-metric">
                            <span>Compared Files</span>
                            <strong>{comparison.changes.files.compared_file_count ?? 0}</strong>
                        </div>

                        <div className="scan-metric">
                            <span>Excluded Files</span>
                            <strong>{comparison.changes.files.excluded_file_count ?? 0}</strong>
                        </div>

                        <div className="scan-metric">
                            <span>Unverified</span>
                            <strong>{comparison.changes.files.unverified_count}</strong>
                        </div>
                        </div>

                        {["added", "removed", "modified", "unchanged", "unverified"].map((type) => {
                        const files = comparison.changes.files[type] || [];

                        return (
                            <div className="file-change-group" key={type}>
                            <h6>{type.toUpperCase()} FILES ({files.length})</h6>

                            {files.length === 0 ? (
                                <p>No {type} files.</p>
                            ) : (
                                <ul>
                                {files.map((file, index) => {
                                    const path =
                                    typeof file === "string" ? file : file.path;

                                    return (
                                    <li key={`${path}-${index}`}>
                                        <strong>{path}</strong>

                                        {type === "modified" && (
                                        <span>
                                            {" "} | Size: {file.before_size_bytes ?? "N/A"} B
                                            {" → "}
                                            {file.after_size_bytes ?? "N/A"} B
                                        </span>
                                        )}
                                    </li>
                                    );
                                })}
                                </ul>
                            )}
                            </div>
                        );
                        })}
                    </>
                    )}
                </div>
                )}


            </div>
            )}

        </div>
        )}
      {/* SCAN REPORT */}

      {selectedReport && (
        <div className="registry-card">

          <div className="registry-section-heading">
            <div>
              <h3>Project Scan Report</h3>
              <p>
                {selectedProject?.name || "Project scan details"}
              </p>
            </div>
          </div>

          <div className="scan-overview-grid">

            <div className="scan-metric">
              <span>Scanned Files</span>
              <strong>{getScanCount(selectedReport)}</strong>
            </div>

            <div className="scan-metric">
              <span>Directories</span>
              <strong>{getDirectoryCount(selectedReport)}</strong>
            </div>

            <div className="scan-metric">
              <span>Warnings</span>
              <strong>{getWarnings(selectedReport).length}</strong>
            </div>

            <div className="scan-metric">
              <span>Languages</span>
              <strong>
                {getArray(selectedReport.languages).length}
              </strong>
            </div>

          </div>

          {getArray(selectedReport.languages).length > 0 && (
            <div className="scan-detail-section">
              <h4>Detected Languages</h4>

              <div className="scan-tag-list">
                {selectedReport.languages.map((language, index) => (
                  <span className="scan-tag" key={index}>
                    {typeof language === "string"
                      ? language
                      : language.name || JSON.stringify(language)}
                  </span>
                ))}
              </div>
            </div>
          )}

          {getArray(selectedReport.frameworks).length > 0 && (
            <div className="scan-detail-section">
              <h4>Detected Frameworks</h4>

              <div className="scan-tag-list">
                {selectedReport.frameworks.map((framework, index) => (
                  <span className="scan-tag" key={index}>
                    {typeof framework === "string"
                      ? framework
                      : framework.name || JSON.stringify(framework)}
                  </span>
                ))}
              </div>
            </div>
          )}

          {getArray(selectedReport.directories).length > 0 && (
            <div className="scan-detail-section">
              <h4>Project Directories</h4>

              <div className="scan-directory-list">
                {selectedReport.directories.map((directory, index) => (
                  <div className="scan-directory-item" key={index}>
                    <span>📁</span>
                    {typeof directory === "string"
                      ? directory
                      : directory.path || directory.name ||
                        JSON.stringify(directory)}
                  </div>
                ))}
              </div>
            </div>
          )}

          {getWarnings(selectedReport).length > 0 && (
            <div className="scan-detail-section">
              <h4>Scan Warnings</h4>

              <ul className="scan-warning-list">
                {getWarnings(selectedReport).map((warning, index) => (
                  <li key={index}>
                    {typeof warning === "string"
                      ? warning
                      : JSON.stringify(warning)}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="scan-detail-section">
            <h4>Complete Raw Scan Report</h4>

            <pre className="registry-report">
              {JSON.stringify(selectedReport, null, 2)}
            </pre>
          </div>

        </div>
      )}
    {understandingData?.report && (() => {
        const report = understandingData.report;
        const summary = report.project_summary || {};
        const architecture = report.architecture_analysis || {};
        const dependencies = report.dependency_analysis || {};
        const sourceArchitecture = report.source_architecture_analysis || {};
        const services = report.service_discovery || {};

        const metricCards = [
          { label: "Files Scanned", value: summary.scanned_file_count ?? 0 },
          { label: "Directories", value: summary.directory_count ?? 0 },
          { label: "Languages", value: summary.languages?.length ?? 0 },
          { label: "Frameworks", value: summary.detected_frameworks?.length ?? 0 }
        ];

        return (
          <div className="registry-card understanding-report">
            <div className="registry-section-heading">
              <div>
                <h3>Project Understanding Report</h3>
                <p>
                  {understandingData.project?.name} · Scan #
                  {understandingData.scan?.id}
                </p>
              </div>
              <span>
                {understandingData.understanding?.analysis_status || "completed"}
              </span>
            </div>

            <div className="scan-overview-grid">
              {metricCards.map((item) => (
                <div className="scan-overview-card" key={item.label}>
                  <span>{item.label}</span>
                  <strong>{item.value}</strong>
                </div>
              ))}
            </div>

            <div className="scan-detail-section">
              <h4>Project Summary</h4>
              <p><strong>Project:</strong> {summary.name || "—"}</p>
              <p><strong>Path:</strong> {summary.path || "—"}</p>
              <p><strong>Scan Mode:</strong> {summary.scan_mode || "—"}</p>

              <h4>Languages</h4>
              <div className="understanding-tags">
                {(summary.languages || []).map((item) => (
                  <span key={item}>{item}</span>
                ))}
              </div>

              <h4>Detected Frameworks</h4>
              <div className="understanding-tags">
                {(summary.detected_frameworks || []).map((item) => (
                  <span key={item}>{item}</span>
                ))}
              </div>
            </div>

            <div className="scan-detail-section">
              <h4>Architecture Analysis</h4>
              <p>
                Detected components:{" "}
                <strong>{architecture.inferred_components?.length ?? 0}</strong>
              </p>

              {(architecture.inferred_components || []).map((item, index) => (
                <div className="understanding-item" key={`${item.name}-${index}`}>
                  <strong>{item.name}</strong>
                  <p>Role: {item.inferred_role || "Not identified"}</p>
                  <p>Technology: {item.ecosystem || "—"}</p>
                  <p>Manifest: {item.manifest || "—"}</p>
                </div>
              ))}

              <p className="understanding-note">
                {architecture.analysis_note || ""}
              </p>
            </div>

            <div className="scan-detail-section">
              <h4>Dependency Health</h4>

              {(() => {
                const version = dependencies.version_analysis || {};
                const risk = dependencies.risk_analysis || {};

                return (
                  <>
                    <div className="scan-overview-grid">
                      <div className="scan-overview-card">
                        <span>Total Packages</span>
                        <strong>{version.total_packages ?? 0}</strong>
                      </div>
                      <div className="scan-overview-card">
                        <span>Version Matches</span>
                        <strong>{version.match_count ?? 0}</strong>
                      </div>
                      <div className="scan-overview-card">
                        <span>High Risks</span>
                        <strong>{risk.high_risk_count ?? 0}</strong>
                      </div>
                      <div className="scan-overview-card">
                        <span>Medium Risks</span>
                        <strong>{risk.medium_risk_count ?? 0}</strong>
                      </div>
                    </div>

                    {(risk.components || []).map((item) => (
                      <div className="understanding-item" key={item.component}>
                        <strong>{item.component}</strong>
                        <p>
                          Risk: {item.risk_level} · Score: {item.risk_score}
                        </p>
                        {(item.findings || []).map((finding, index) => (
                          <p key={index}>
                            {finding.severity}: {finding.message}
                            {finding.recommendation && (
                              <> — Recommendation: {finding.recommendation}</>
                            )}
                          </p>
                        ))}
                      </div>
                    ))}

                    {(dependencies.lockfile_findings || []).map((item, index) => (
                      <p key={index}>
                        <strong>{item.component}:</strong> {item.message}
                      </p>
                    ))}
                  </>
                );
              })()}
            </div>

            
            <div className="scan-detail-section">
              <h4>Service Discovery</h4>

              <div className="scan-overview-grid">
                <div className="scan-overview-card">
                  <span>Technology Compatible</span>
                  <strong>{services.compatible_service_count ?? 0}</strong>
                </div>

                <div className="scan-overview-card">
                  <span>Ready to Use</span>
                  <strong>{services.ready_service_count ?? 0}</strong>
                </div>

                <div className="scan-overview-card">
                  <span>Development Required</span>
                  <strong>{services.development_required_count ?? 0}</strong>
                </div>

                <div className="scan-overview-card">
                  <span>Technology Incompatible</span>
                  <strong>{services.unavailable_service_count ?? 0}</strong>
                </div>
              </div>

              <h4>Compatible Services</h4>

              {(services.compatible_services || []).map((item) => {
  const serviceDestinations = {
    project_overview: "project-understanding",
    playwright_testing: "recent-runs",
    test_data_intelligence: "test-data-intelligence",
    failure_intelligence: "failure-analytics"
  };

  const destination = serviceDestinations[item.id];

  const canNavigate =
    item.availability_status === "ready" &&
    Boolean(destination) &&
    typeof onNavigateToService === "function";

  return (
    <button
      type="button"
      className={`understanding-item service-discovery-card ${
        canNavigate ? "service-ready-clickable" : "service-not-clickable"
      }`}
      key={item.id}
      disabled={!canNavigate}
      onClick={() => onNavigateToService(destination, selectedProject)}
    >
      <strong>{item.name}</strong>

      <p>{item.description}</p>

      <p>
        Availability:{" "}
        {item.availability_status === "ready"
          ? "Ready to use"
          : "Development required"}
        {" · "}
        Implementation: {item.implementation_status}
      </p>

      {canNavigate && (
        <span className="service-navigation-hint">
          Open service →
        </span>
      )}
    </button>
  );
})}

              {(services.unavailable_services || []).length > 0 && (
                <>
                  <h4>Services with Missing Prerequisites</h4>

                  {services.unavailable_services.map((item) => (
                    <div className="understanding-item" key={item.id}>
                      <strong>{item.name}</strong>
                      <p>{item.description}</p>
                      <p>
                        Missing prerequisites: {item.missing_prerequisites.join(", ")}
                      </p>
                    </div>
                  ))}
                </>
              )}
            </div>


            <div className="scan-detail-section">
              <h4>Warnings</h4>
              {(report.warnings || []).length === 0 ? (
                <p>No warnings reported.</p>
              ) : (
                <ul>
                  {report.warnings.map((warning, index) => (
                    <li key={index}>{typeof warning === "string"
                      ? warning
                      : JSON.stringify(warning)}</li>
                  ))}
                </ul>
              )}
            </div>

            <details className="scan-detail-section">
              <summary>View Complete Raw Understanding Report</summary>
              <pre className="registry-report">
                {JSON.stringify(report, null, 2)}
              </pre>
            </details>
          </div>
        );
      })()}
      
    </section>
  );
}

export default ProjectRegistry;
