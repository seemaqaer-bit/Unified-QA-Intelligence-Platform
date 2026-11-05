
import React, { useCallback, useEffect, useState } from "react";
import "./ProjectRegistry.css";

const API_URL = "http://127.0.0.1:8000";

function ProjectRegistry() {
  const [projectPath, setProjectPath] = useState(
    "D:\\unified-qa-platform"
  );

  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(false);
  const [registering, setRegistering] = useState(false);
  const [scanningId, setScanningId] = useState(null);

  const [selectedProject, setSelectedProject] = useState(null);
  const [scanHistory, setScanHistory] = useState([]);
  const [selectedReport, setSelectedReport] = useState(null);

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

  const loadScanHistory = async (project) => {
    setSelectedProject(project);
    setSelectedReport(null);
    setScanHistory([]);

    try {
      const data = await apiRequest(
        `/api/projects/${project.id}/scans`
      );

      setScanHistory(
        Array.isArray(data.scans) ? data.scans : []
      );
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

    </section>
  );
}

export default ProjectRegistry;
