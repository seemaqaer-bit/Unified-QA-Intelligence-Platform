
import React, { useState } from "react";

const API_URL = "http://127.0.0.1:8000";

function ProjectUnderstanding() {
  const [projectPath, setProjectPath] = useState(
    "D:\\unified-qa-platform"
  );
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const analyzeProject = async () => {
    if (!projectPath.trim()) {
      setError("Please enter a project path.");
      return;
    }

    setLoading(true);
    setError("");
    setReport(null);

    try {
      const response = await fetch(
        `${API_URL}/api/project-understanding/analyze`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({
            project_path: projectPath.trim()
          })
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || "Project analysis failed."
        );
      }

      setReport(data.report);
    } catch (err) {
      setError(err.message || "Unable to connect to backend.");
    } finally {
      setLoading(false);
    }
  };

  const dependency = report?.dependency_analysis;
  const risk = dependency?.risk_analysis;
  const summary = report?.project_summary;
  const architecture = report?.source_architecture_analysis;
  const services = report?.service_discovery;

  return (
    <section className="project-understanding">

      <h2>Project Understanding Engine</h2>

      <p>
        Scan and understand project structure, architecture,
        dependencies and available engineering services.
      </p>

      <div className="project-understanding-controls">
        <input
          type="text"
          value={projectPath}
          onChange={(e) => setProjectPath(e.target.value)}
          placeholder="Enter project directory path"
        />

        <button
          type="button"
          onClick={analyzeProject}
          disabled={loading}
        >
          {loading ? "Analyzing..." : "Analyze Project"}
        </button>
      </div>

      {error && (
        <p className="project-understanding-error">
          {error}
        </p>
      )}

      {report && (
        <>
          <h3>Project Summary</h3>

          <div className="project-understanding-grid">
            <div className="summary-card">
              <h4>Project</h4>
              <p>{summary?.name}</p>
            </div>

            <div className="summary-card">
              <h4>Scanned Files</h4>
              <p>{summary?.scanned_file_count}</p>
            </div>

            <div className="summary-card">
              <h4>Components</h4>
              <p>{dependency?.component_count}</p>
            </div>

            <div className="summary-card">
              <h4>Detected Services</h4>
              <p>{services?.compatible_service_count}</p>
            </div>
          </div>

          <h3>Architecture Layers</h3>

          <div className="project-understanding-list">
            {architecture?.detected_architecture_layers?.map(
              (layer) => (
                <span key={layer}>{layer}</span>
              )
            )}
          </div>

          <h3>Dependency Risk Summary</h3>

          <div className="project-understanding-grid">
            <div className="summary-card">
              <h4>Healthy</h4>
              <p>{risk?.healthy_count ?? 0}</p>
            </div>

            <div className="summary-card">
              <h4>Low Risk</h4>
              <p>{risk?.low_risk_count ?? 0}</p>
            </div>

            <div className="summary-card">
              <h4>Medium Risk</h4>
              <p>{risk?.medium_risk_count ?? 0}</p>
            </div>

            <div className="summary-card">
              <h4>High Risk</h4>
              <p>{risk?.high_risk_count ?? 0}</p>
            </div>
          </div>

          <h3>Component Risk Details</h3>

          <div className="project-understanding-table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Component</th>
                  <th>Risk Score</th>
                  <th>Risk Level</th>
                  <th>Findings</th>
                </tr>
              </thead>

              <tbody>
                {risk?.components?.map((item) => (
                  <tr key={item.manifest}>
                    <td>{item.component}</td>
                    <td>{item.risk_score}</td>
                    <td>{item.risk_level}</td>
                    <td>{item.finding_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h3>Detected Frameworks</h3>

          <div className="project-understanding-list">
            {summary?.detected_frameworks?.map((framework) => (
              <span key={framework}>{framework}</span>
            ))}
          </div>

          <h3>Lockfile Findings</h3>

          {dependency?.lockfile_findings?.length > 0 ? (
            <ul>
              {dependency.lockfile_findings.map((finding, index) => (
                <li key={`${finding.manifest}-${index}`}>
                  <strong>{finding.component}:</strong>{" "}
                  {finding.message}
                </li>
              ))}
            </ul>
          ) : (
            <p>No missing lockfiles detected.</p>
          )}
        </>
      )}
    </section>
  );
}

export default ProjectUnderstanding;
