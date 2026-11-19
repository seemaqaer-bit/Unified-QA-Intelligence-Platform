
import { useEffect, useState } from "react";
import JavaScriptAutomation from "./JavaScriptAutomation";
import { apiFetch } from "../services/apiClient";



function TestCases({
  projectId: globalProjectId,
  onProjectChange,
}) {
  const [projects, setProjects] = useState([]);
  const [requirements, setRequirements] = useState([]);
  const [testCases, setTestCases] = useState([]);

  const [selectedProject, setSelectedProject] = useState("");
  const [selectedRequirement, setSelectedRequirement] = useState("");
  const [reviewStatus, setReviewStatus] = useState("all");

  const [reviewer, setReviewer] = useState("");
  const [reviewComment, setReviewComment] = useState("");
  const [reviewingId, setReviewingId] = useState(null);

  const [reviewHistory, setReviewHistory] = useState({});
  const [historyLoadingId, setHistoryLoadingId] = useState(null);

  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [reviewing, setReviewing] = useState(false);

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  useEffect(() => {
    loadProjects();
  }, []);

  useEffect(() => {
  if (!globalProjectId || projects.length === 0) return;

  const matchingProject = projects.find(
    (project) => String(project.id) === String(globalProjectId)
  );

  if (
    matchingProject &&
    selectedProject !== String(matchingProject.id)
  ) {
    setSelectedProject(String(matchingProject.id));
    loadRequirements(String(matchingProject.id));
  }
  }, [globalProjectId, projects, selectedProject]);

  async function loadProjects() {
    setLoading(true);
    setError("");

    try {
      const response = await apiFetch(`/api/projects/`);
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Unable to load projects.");
      }

      setProjects(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function loadRequirements(projectId) {
    setRequirements([]);
    setTestCases([]);
    setSelectedRequirement("");
    setReviewHistory({});

    if (!projectId) return;

    setLoading(true);
    setError("");

    try {
      const response = await apiFetch(
        `/api/projects/${encodeURIComponent(projectId)}/requirements/`
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Unable to load requirements.");
      }

      setRequirements(data.requirements || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function loadTestCases(projectId, requirementId, status = reviewStatus) {
    if (!projectId || !requirementId) {
      setTestCases([]);
      return;
    }

    setLoading(true);
    setError("");

    try {
      const params = new URLSearchParams({
        requirement_id: requirementId,
      });

      if (status !== "all") {
        params.append("review_status", status);
      }

      const response = await apiFetch(
        `/api/projects/${encodeURIComponent(projectId)}/test-cases/?${params.toString()}`
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Unable to load test cases.");
      }

      setTestCases(
        Array.isArray(data) ? data : data.test_cases || []
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleGenerate() {
    if (!selectedProject || !selectedRequirement) {
      setError("Please select a project and requirement.");
      return;
    }

    setGenerating(true);
    setError("");
    setSuccess("");

    try {
      const response = await apiFetch(
        `/api/projects/${encodeURIComponent(selectedProject)}/test-cases/generate/${encodeURIComponent(selectedRequirement)}`,
        { method: "POST" }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Test case generation failed.");
      }

      setSuccess(
        `Generated: ${data.generated_count}, Inserted: ${data.inserted_count}, Updated: ${data.updated_count}, Skipped: ${data.skipped_count}`
      );

      await loadTestCases(selectedProject, selectedRequirement);
    } catch (err) {
      setError(err.message);
    } finally {
      setGenerating(false);
    }
  }

  async function handleReview(testCaseId, decision) {
    if (!reviewer.trim() || reviewer.trim().length < 2) {
      setError("Please enter a valid reviewer name.");
      return;
    }

    if (decision === "rejected" && !reviewComment.trim()) {
      setError("A rejection comment is required.");
      return;
    }

    setReviewing(true);
    setError("");
    setSuccess("");

    try {
      const response = await apiFetch(
        `/api/projects/${encodeURIComponent(selectedProject)}/test-cases/${encodeURIComponent(testCaseId)}/review`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            decision,
            reviewer: reviewer.trim(),
            comment: reviewComment.trim() || null,
          }),
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Test case review failed.");
      }

      setSuccess(`Test case ${data.review_status} successfully.`);

      setReviewer("");
      setReviewComment("");
      setReviewingId(null);

      await loadTestCases(selectedProject, selectedRequirement);
    } catch (err) {
      setError(err.message);
    } finally {
      setReviewing(false);
    }
  }

  async function handleReviewHistory(testCaseId) {
    setHistoryLoadingId(testCaseId);
    setError("");

    try {
      const response = await apiFetch(
        `/api/projects/${encodeURIComponent(selectedProject)}/test-cases/${encodeURIComponent(testCaseId)}/review-history`
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Unable to load review history.");
      }

      setReviewHistory((previous) => ({
        ...previous,
        [testCaseId]: data.review_history || [],
      }));
    } catch (err) {
      setError(err.message);
    } finally {
      setHistoryLoadingId(null);
    }
  }

  function handleProjectChange(event) {
    const projectId = event.target.value;

    setSelectedProject(projectId);
    if (onProjectChange) {
        onProjectChange(projectId);
      }
    setSelectedRequirement("");
    setRequirements([]);
    setTestCases([]);
    setReviewHistory({});

    if (projectId) {
      loadRequirements(projectId);
    }
  }

  function handleRequirementChange(event) {
    const requirementId = event.target.value;

    setSelectedRequirement(requirementId);
    setReviewHistory({});

    if (requirementId) {
      loadTestCases(selectedProject, requirementId);
    } else {
      setTestCases([]);
    }
  }

  function handleStatusChange(event) {
    const status = event.target.value;
    setReviewStatus(status);

    if (selectedProject && selectedRequirement) {
      loadTestCases(selectedProject, selectedRequirement, status);
    }
  }

  const counts = {
    total: testCases.length,
    positive: testCases.filter((item) => item.test_type === "positive").length,
    negative: testCases.filter((item) => item.test_type === "negative").length,
    validation: testCases.filter((item) => item.test_type === "validation").length,
    pending: testCases.filter((item) => item.review_status === "pending").length,
    approved: testCases.filter((item) => item.review_status === "approved").length,
    rejected: testCases.filter((item) => item.review_status === "rejected").length,
  };

  return (
    <section className="test-cases-page">
      <div className="test-cases-heading">
        <div>
          <p className="eyebrow">TEST DESIGN & QUALITY REVIEW</p>
          <h2>Test Cases</h2>
          <p>Generate, inspect and approve requirement-based test cases.</p>
        </div>
      </div>

      {error && <div className="project-message error">{error}</div>}
      {success && <div className="project-message success">{success}</div>}

      <div className="project-form-card">
        <h3>Test Case Generation</h3>

        <label>
          Select Project
          <select value={selectedProject} onChange={handleProjectChange}>
            <option value="">Choose a project</option>
            {projects.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </select>
        </label>

        <label>
          Select Requirement
          <select
            value={selectedRequirement}
            onChange={handleRequirementChange}
            disabled={!selectedProject || requirements.length === 0}
          >
            <option value="">Choose an approved requirement</option>
            {requirements.map((requirement) => (
              <option
                key={requirement.id}
                value={requirement.id}
                disabled={requirement.review_status !== "approved"}
              >
                {requirement.requirement_key} - {requirement.title}
                {requirement.review_status !== "approved"
                  ? " (Not approved)"
                  : ""}
              </option>
            ))}
          </select>
        </label>

        <button
          type="button"
          onClick={handleGenerate}
          disabled={
            generating ||
            !selectedProject ||
            !selectedRequirement
          }
        >
          {generating ? "Generating..." : "Generate Test Cases"}
        </button>
      </div>

      {selectedRequirement && (
        <>
          <div className="workspace-stats">
            <div className="status-card">
              <span className="card-label">Total Cases</span>
              <strong>{counts.total}</strong>
            </div>
            <div className="status-card">
              <span className="card-label">Positive</span>
              <strong>{counts.positive}</strong>
            </div>
            <div className="status-card">
              <span className="card-label">Negative</span>
              <strong>{counts.negative}</strong>
            </div>
            <div className="status-card">
              <span className="card-label">Validation</span>
              <strong>{counts.validation}</strong>
            </div>
          </div>

          <div className="workspace-stats">
            <div className="status-card">
              <span className="card-label">Pending Review</span>
              <strong>{counts.pending}</strong>
            </div>
            <div className="status-card">
              <span className="card-label">Approved</span>
              <strong>{counts.approved}</strong>
            </div>
            <div className="status-card">
              <span className="card-label">Rejected</span>
              <strong>{counts.rejected}</strong>
            </div>
          </div>

          <div className="project-list-card">
            <div className="project-list-heading">
              <h3>Generated Test Cases</h3>

              <label>
                Review Status
                <select value={reviewStatus} onChange={handleStatusChange}>
                  <option value="all">All</option>
                  <option value="pending">Pending</option>
                  <option value="approved">Approved</option>
                  <option value="rejected">Rejected</option>
                </select>
              </label>
            </div>

            {loading ? (
              <p>Loading test cases...</p>
            ) : testCases.length === 0 ? (
              <p>No test cases found for this selection.</p>
            ) : (
              <div className="test-case-list">
                {testCases.map((testCase) => (
                  <article className="test-case-item" key={testCase.id}>
                    <div className="test-case-header">
                      <div>
                        <h4>
                          TC-{String(testCase.id).padStart(3, "0")} -{" "}
                          {testCase.title}
                        </h4>
                        <small>
                          {testCase.criterion_key || "Acceptance criterion"} |
                          Priority: {testCase.priority}
                        </small>
                      </div>

                      <div className="test-case-badges">
                        <span className={`test-type ${testCase.test_type}`}>
                          {testCase.test_type}
                        </span>
                        <span className={`review-status ${testCase.review_status}`}>
                          {testCase.review_status}
                        </span>
                      </div>
                    </div>

                    <div className="test-case-details">
                      <p><strong>Preconditions:</strong> {testCase.preconditions || "Not specified"}</p>

                      <strong>Test Steps:</strong>
                      {Array.isArray(testCase.test_steps) ? (
                        <ol>
                          {testCase.test_steps.map((step, index) => (
                            <li key={index}>{step}</li>
                          ))}
                        </ol>
                      ) : (
                        <p>{testCase.test_steps || "No steps specified"}</p>
                      )}

                      <p><strong>Test Data:</strong> {testCase.test_data || "Not specified"}</p>
                      <p><strong>Expected Result:</strong> {testCase.expected_result || "Not specified"}</p>
                    </div>

                    {testCase.review_status === "pending" && (
                      <div className="requirement-review-panel">
                        <h5>QA Review</h5>

                        <label>
                          Reviewer Name
                          <input
                            type="text"
                            value={reviewingId === testCase.id ? reviewer : ""}
                            onChange={(event) => {
                              setReviewingId(testCase.id);
                              setReviewer(event.target.value);
                            }}
                            placeholder="Enter reviewer name"
                            minLength={2}
                            maxLength={100}
                          />
                        </label>

                        <label>
                          Review Comment
                          <textarea
                            value={reviewingId === testCase.id ? reviewComment : ""}
                            onChange={(event) => {
                              setReviewingId(testCase.id);
                              setReviewComment(event.target.value);
                            }}
                            placeholder="Enter review observations or rejection reason"
                            maxLength={2000}
                          />
                        </label>

                        <div className="review-actions">
                          <button
                            type="button"
                            disabled={reviewing}
                            onClick={() => handleReview(testCase.id, "approved")}
                          >
                            {reviewing ? "Saving..." : "Approve"}
                          </button>

                          <button
                            type="button"
                            disabled={reviewing}
                            onClick={() => handleReview(testCase.id, "rejected")}
                          >
                            {reviewing ? "Saving..." : "Reject"}
                          </button>
                        </div>
                      </div>
                    )}

                    <div className="review-history-panel">
                      <button
                        type="button"
                        onClick={() => handleReviewHistory(testCase.id)}
                        disabled={historyLoadingId === testCase.id}
                      >
                        {historyLoadingId === testCase.id
                          ? "Loading History..."
                          : "View Review History"}
                      </button>

                      {reviewHistory[testCase.id] && (
                        <div className="review-history-entries">
                          {reviewHistory[testCase.id].length === 0 ? (
                            <p>No review history available.</p>
                          ) : (
                            reviewHistory[testCase.id].map((entry) => (
                              <div key={entry.id}>
                                <strong>{entry.decision}</strong>
                                <p>Reviewer: {entry.reviewer}</p>
                                <p>Comment: {entry.comment || "No comment"}</p>
                                <small>{entry.reviewed_at}</small>
                              </div>
                            ))
                          )}
                        </div>
                      )}
                    </div>
                    <JavaScriptAutomation
                      projectId={selectedProject}
                      testCase={testCase}
                    />
                  </article>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}

export default TestCases;
