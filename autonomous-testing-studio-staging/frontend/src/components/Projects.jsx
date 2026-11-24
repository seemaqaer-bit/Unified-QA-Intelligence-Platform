
import { useEffect, useRef, useState } from "react";
import { apiFetch } from "../services/apiClient";



function Projects({
  view = "projects",
  projectId,
  onProjectChange,
}) {
  const [projects, setProjects] = useState([]);
  const [selectedProject, setSelectedProject] = useState(null);
  const workspaceRequestRef = useRef(0);
  const projectsRequestRef = useRef(0);

  const [documents, setDocuments] = useState([]);
  const [requirements, setRequirements] = useState([]);

  const [loading, setLoading] = useState(true);
  const [workspaceLoading, setWorkspaceLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [extractingId, setExtractingId] = useState(null);
  const [reviewingId, setReviewingId] = useState(null);
const [reviewer, setReviewer] = useState("");
const [reviewComment, setReviewComment] = useState("");
const [reviewing, setReviewing] = useState(false);

const [reviewHistory, setReviewHistory] = useState({});
const [historyLoadingId, setHistoryLoadingId] = useState(null);

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [selectedFile, setSelectedFile] = useState(null);

  const fileInputRef = useRef(null);

  const MAX_DOCUMENT_SIZE = 20 * 1024 * 1024;

  const SUPPORTED_DOCUMENT_EXTENSIONS = [
    ".pdf",
    ".docx",
    ".txt",
  ];

  const [form, setForm] = useState({
    name: "",
    application_url: "",
    environment: "test",
  });

  async function loadProjects() {
  const requestId = ++projectsRequestRef.current;

  setLoading(true);
  setError("");

  try {
    const response = await apiFetch("/api/projects/");

    if (!response.ok) {
      throw new Error("Unable to load projects.");
    }

    const data = await response.json();

    if (requestId !== projectsRequestRef.current) {
      return;
    }

    if (!Array.isArray(data)) {
      throw new Error("Invalid project list response.");
    }

    setProjects(data);
  } catch (err) {
    if (requestId === projectsRequestRef.current) {
      setError(err.message || "Backend connection failed.");
    }
  } finally {
    if (requestId === projectsRequestRef.current) {
      setLoading(false);
    }
  }
  }


async function loadWorkspace(project) {
  if (!project?.id) return;

  const requestId = ++workspaceRequestRef.current;

  setSelectedProject(project);

  if (onProjectChange) {
    onProjectChange(String(project.id));
  }

  setWorkspaceLoading(true);
  setDocuments([]);
  setRequirements([]);
  setError("");
  setSuccess("");

  try {
    const projectId = encodeURIComponent(project.id);

    const [documentResponse, requirementResponse] = await Promise.all([
      apiFetch(`/api/projects/${projectId}/documents/`),
      apiFetch(`/api/projects/${projectId}/requirements/`),
    ]);

    if (requestId !== workspaceRequestRef.current) {
      return;
    }

    if (!documentResponse.ok) {
      throw new Error("Unable to load project documents.");
    }

    if (!requirementResponse.ok) {
      throw new Error("Unable to load project requirements.");
    }

    const documentData = await documentResponse.json();
    const requirementData = await requirementResponse.json();

    if (requestId !== workspaceRequestRef.current) {
      return;
    }

    setDocuments(documentData.documents || []);
    setRequirements(requirementData.requirements || []);
  } catch (err) {
    if (requestId === workspaceRequestRef.current) {
      setError(err.message || "Unable to load project workspace.");
    }
  } finally {
    if (requestId === workspaceRequestRef.current) {
      setWorkspaceLoading(false);
    }
  }
  }


  useEffect(() => {
    loadProjects();
  }, []);

  useEffect(() => {
  return () => {
    workspaceRequestRef.current += 1;
    projectsRequestRef.current += 1;
  };
  }, []);

  useEffect(() => {
  if (!projectId || projects.length === 0) return;

  const matchingProject = projects.find(
    (project) => String(project.id) === String(projectId)
  );

  if (
    matchingProject &&
    selectedProject?.id !== matchingProject.id
  ) {
    loadWorkspace(matchingProject);
  }
  }, [projectId, projects]);

  function handleChange(event) {
    const { name, value } = event.target;

    setForm((previous) => ({
      ...previous,
      [name]: value,
    }));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setSuccess("");

    if (!form.name.trim()) {
      setError("Please enter a project name.");
      return;
    }

    setSaving(true);

    try {
      const payload = {
        name: form.name.trim(),
        application_url: form.application_url.trim() || null,
        environment: form.environment,
      };

      const response = await apiFetch(`/api/projects/`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail
            ? JSON.stringify(data.detail)
            : "Project creation failed."
        );
      }

      setSuccess(`Project "${data.name}" created successfully.`);

      setForm({
        name: "",
        application_url: "",
        environment: "test",
      });

      await loadProjects();
    } catch (err) {
      setError(err.message || "Unable to create project.");
    } finally {
      setSaving(false);
    }
  }

  function handleFileSelection(event) {
  const file = event.target.files?.[0];

  setError("");
  setSuccess("");

  if (!file) {
    setSelectedFile(null);
    return;
  }

  const extension = `.${file.name.split(".").pop().toLowerCase()}`;

  if (!SUPPORTED_DOCUMENT_EXTENSIONS.includes(extension)) {
    setSelectedFile(null);
    event.target.value = "";
    setError("Unsupported file format. Please select PDF, DOCX or TXT.");
    return;
  }

  if (file.size === 0) {
    setSelectedFile(null);
    event.target.value = "";
    setError("Empty documents cannot be uploaded.");
    return;
  }

  if (file.size > MAX_DOCUMENT_SIZE) {
    setSelectedFile(null);
    event.target.value = "";
    setError("Maximum document size is 20 MB.");
    return;
  }

  setSelectedFile(file);
  }

  async function handleUpload(event) {
    event.preventDefault();

    if (!selectedProject || !selectedFile) {
      setError("Please select a document first.");
      return;
    }

    setUploading(true);
    setError("");
    setSuccess("");

    try {
      const formData = new FormData();
      formData.append("file", selectedFile);

      const response = await apiFetch(
        `/api/projects/${encodeURIComponent(selectedProject.id)}/documents/upload`,
        {
          method: "POST",
          body: formData,
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail
            ? JSON.stringify(data.detail)
            : "Document upload failed."
        );
      }

      setSuccess(data.message || "Document uploaded successfully.");
      setSelectedFile(null);

      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }

      await loadWorkspace(selectedProject);
    } catch (err) {
      setError(err.message || "Unable to upload document.");
    } finally {
      setUploading(false);
    }
  }

  async function handleExtract(documentId) {
    if (!selectedProject) return;

    setExtractingId(documentId);
    setError("");
    setSuccess("");

    try {
      const response = await apiFetch(
        `/api/projects/${encodeURIComponent(selectedProject.id)}/requirements/extract/${encodeURIComponent(documentId)}`,
        {
          method: "POST",
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail
            ? JSON.stringify(data.detail)
            : "Requirement extraction failed."
        );
      }

      setSuccess(
        `${data.requirements_saved} requirement(s) extracted and saved successfully.`
      );

      await loadWorkspace(selectedProject);
    } catch (err) {
      setError(err.message || "Requirement extraction failed.");
    } finally {
      setExtractingId(null);
    }
  }

  async function handleReview(requirementId, decision) {
  if (!selectedProject) return;

  if (!reviewer.trim()) {
    setError("Please enter the reviewer name.");
    return;
  }

  if (reviewer.trim().length < 2) {
    setError("Reviewer name must contain at least 2 characters.");
    return;
  }

  if (
    decision === "rejected" &&
    !reviewComment.trim()
  ) {
    setError("A rejection comment is required.");
    return;
  }

  setReviewing(true);
  setError("");
  setSuccess("");

  try {
    const response = await apiFetch(
      `/api/projects/${encodeURIComponent(selectedProject.id)}/requirements/${encodeURIComponent(requirementId)}/review`,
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
      throw new Error(
        data.detail
          ? JSON.stringify(data.detail)
          : "Requirement review failed."
      );
    }

    setRequirements((previous) =>
      previous.map((item) =>
        item.id === requirementId
          ? { ...item, review_status: data.review_status }
          : item
      )
    );

    setSuccess(
      `Requirement ${data.review_status} successfully.`
    );

    setReviewingId(null);
    setReviewer("");
    setReviewComment("");

  } catch (err) {
    setError(err.message || "Unable to save requirement review.");
  } finally {
    setReviewing(false);
  }
}

async function handleReviewHistory(requirementId) {
  if (!selectedProject) return;

  setHistoryLoadingId(requirementId);
  setError("");

  try {
    const response = await apiFetch(
      `/api/projects/${encodeURIComponent(selectedProject.id)}/requirements/${encodeURIComponent(requirementId)}/review-history`
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        data.detail
          ? JSON.stringify(data.detail)
          : "Unable to load review history."
      );
    }

    setReviewHistory((previous) => ({
      ...previous,
      [requirementId]: data.history || [],
    }));

  } catch (err) {
    setError(err.message || "Unable to load review history.");
  } finally {
    setHistoryLoadingId(null);
  }
    }

  useEffect(() => {
    if (selectedProject) {
      // Workspace data is loaded when a project is selected.
    }
  }, [selectedProject]);

  return (
    <section className="projects-page">
      <div className="projects-heading">
        <div>
          <p className="eyebrow">WORKSPACE MANAGEMENT</p>
          <h2>
            {view === "requirements" ? "Requirements" : "Projects"}
          </h2>
          <p>
            {view === "requirements"
              ? "Upload BRD, FRD and user-story documents, extract requirements and manage QA reviews."
              : "Manage application projects for autonomous testing."}
          </p>
        </div>

        <div className="project-count">
          <strong>{projects.length}</strong>
          <span>Total Projects</span>
        </div>
      </div>

      {error && <div className="project-message error">{error}</div>}
      {success && <div className="project-message success">{success}</div>}
      {view !== "requirements" && (
      <div className="project-form-card">
        <h3>Create New Project</h3>

        <form onSubmit={handleSubmit}>
          <label>
            Project Name
            <input
              type="text"
              name="name"
              value={form.name}
              onChange={handleChange}
              placeholder="e.g. Banking Application"
              minLength={2}
              maxLength={150}
              required
            />
          </label>

          <label>
            Application URL
            <input
              type="url"
              name="application_url"
              value={form.application_url}
              onChange={handleChange}
              placeholder="https://example.com"
            />
          </label>

          <label>
            Environment
            <select
              name="environment"
              value={form.environment}
              onChange={handleChange}
            >
              <option value="test">Test</option>
              <option value="staging">Staging</option>
              <option value="development">Development</option>
              <option value="production">Production</option>
            </select>
          </label>

          <button type="submit" disabled={saving}>
            {saving ? "Creating..." : "Create Project"}
          </button>
        </form>
      </div>
      )}

      <div className="project-list-card">
        <div className="project-list-heading">
          <h3>Project Workspace</h3>

          <button type="button" onClick={loadProjects} disabled={loading}>
            {loading ? "Loading..." : "Refresh"}
          </button>
        </div>

        {loading ? (
          <p>Loading projects...</p>
        ) : projects.length === 0 ? (
          <p className="empty-projects">
            No projects found. Create your first project above.
          </p>
        ) : (
          <div className="project-list">
            {projects.map((project) => (
              <article
                className={`project-item ${
                  selectedProject?.id === project.id
                    ? "selected-project"
                    : ""
                }`}
                key={project.id}
              >
                <div>
                  <h4>{project.name}</h4>
                  <p>
                    {project.application_url ||
                      "No application URL configured"}
                  </p>
                  <small>
                    Project ID: {project.id} | Environment:{" "}
                    {project.environment}
                  </small>
                </div>

                <button
                  type="button"
                  onClick={() => loadWorkspace(project)}
                >
                  {selectedProject?.id === project.id
                    ? "Selected"
                    : "Open Workspace"}
                </button>
              </article>
            ))}
          </div>
        )}
      </div>

      {selectedProject && (
        <section className="project-workspace">
          <div className="workspace-heading">
            <p className="eyebrow">SELECTED PROJECT WORKSPACE</p>
            <h2>{selectedProject.name}</h2>
            <p>
              Project ID: {selectedProject.id} | Environment:{" "}
              {selectedProject.environment}
            </p>
          </div>

          {workspaceLoading ? (
            <p>Loading workspace data...</p>
          ) : (
            <>
              <div className="workspace-stats">
                <div className="status-card">
                  <span className="card-label">Documents</span>
                  <strong>{documents.length}</strong>
                </div>

                <div className="status-card">
                  <span className="card-label">Requirements</span>
                  <strong>{requirements.length}</strong>
                </div>

                <div className="status-card">
                  <span className="card-label">Acceptance Criteria</span>
                  <strong>
                    {requirements.reduce(
                      (total, item) =>
                        total +
                        (Array.isArray(item.acceptance_criteria)
                          ? item.acceptance_criteria.length
                          : 0),
                          0
                    )}
                  </strong>
                </div>
              </div>

              <div className="project-form-card">
                <h3>Upload Requirement Document</h3>
                <p>Supported formats: PDF, DOCX and TXT. Maximum size: 20 MB.</p>

                <form onSubmit={handleUpload}>
                  <label>
                    Select Document
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept=".pdf,.docx,.txt"
                      onChange={handleFileSelection}
                      required
                    />
                  </label>

                  <button type="submit" disabled={uploading || !selectedFile}>
                    {uploading ? "Uploading..." : "Upload Document"}
                  </button>
                </form>
              </div>

              <div className="project-list-card">
                <h3>Uploaded Documents</h3>

                {documents.length === 0 ? (
                  <p>No documents uploaded for this project.</p>
                ) : (
                  <div className="project-list">
                    {documents.map((document) => (
                      <article className="project-item" key={document.id}>
                        <div>
                          <h4>{document.file_name}</h4>
                          <small>
                            Document ID: {document.id} | Type:{" "}
                            {document.file_type} | Status:{" "}
                            {document.processing_status}
                          </small>
                        </div>

                        <button
                          type="button"
                          onClick={() => handleExtract(document.id)}
                          disabled={extractingId !== null}
                        >
                          {extractingId === document.id
                            ? "Extracting..."
                            : "Extract Requirements"}
                        </button>
                      </article>
                    ))}
                  </div>
                )}
              </div>

              <div className="project-list-card">
                <h3>Extracted Requirements</h3>

                {requirements.length === 0 ? (
                  <p>
                    No requirements found. Upload a BRD, FRD or user story
                    document and extract its requirements.
                  </p>
                ) : (
                  <div className="requirements-list">
                    {requirements.map((requirement) => (
                      <article
                        className="requirement-item"
                        key={requirement.id}
                      >
                        <div className="requirement-heading">
                          <div>
                            <h4>
                              {requirement.requirement_key} -{" "}
                              {requirement.title}
                            </h4>
                            <small>
                              Source: {requirement.file_name || "Document"} |
                              Priority: {requirement.priority}
                            </small>
                          </div>

                          <span className="project-status">
                            {requirement.review_status}
                          </span>
                        </div>

                        <p>{requirement.description}</p>

                        <h5>
                            Acceptance Criteria (
                            {Array.isArray(requirement.acceptance_criteria)
                              ? requirement.acceptance_criteria.length
                              : 0}
                            )
                          </h5>

                          {Array.isArray(requirement.acceptance_criteria) &&
                          requirement.acceptance_criteria.length > 0 ? (
                            <ol>
                              {requirement.acceptance_criteria.map((criterion) => (
                                <li key={criterion.id}>
                                  <strong>{criterion.criterion_key}:</strong>{" "}
                                  {criterion.description}
                                </li>
                              ))}
                            </ol>
                          ) : (
                            <p className="note">
                              No acceptance criteria extracted for this requirement.
                            </p>
                          )}

                          {requirement.review_status === "pending" && (
                        <div className="requirement-review-panel">
                            <h5>Requirement Review</h5>

                            <label>
                            Reviewer Name
                            <input
                                type="text"
                                value={reviewingId === requirement.id ? reviewer : ""}
                                onChange={(event) => {
                                setReviewingId(requirement.id);
                                setReviewer(event.target.value);
                                }}
                                placeholder="Enter QA reviewer name"
                                minLength={2}
                                maxLength={100}
                            />
                            </label>

                            <label>
                            Review Comment
                            <textarea
                                value={reviewingId === requirement.id ? reviewComment : ""}
                                onChange={(event) => {
                                setReviewingId(requirement.id);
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
                                onClick={() => handleReview(requirement.id, "approved")}
                            >
                                {reviewing ? "Saving..." : "Approve"}
                            </button>

                            <button
                                type="button"
                                disabled={reviewing}
                                onClick={() => handleReview(requirement.id, "rejected")}
                            >
                                {reviewing ? "Saving..." : "Reject"}
                            </button>
                            </div>
                        </div>
                        )}

                        <div className="review-history-panel">
                        <button
                            type="button"
                            onClick={() => handleReviewHistory(requirement.id)}
                            disabled={historyLoadingId === requirement.id}
                        >
                            {historyLoadingId === requirement.id
                            ? "Loading History..."
                            : "View Review History"}
                        </button>

                        {reviewHistory[requirement.id] && (
                            <div>
                            {reviewHistory[requirement.id].length === 0 ? (
                                <p>No review history available.</p>
                            ) : (
                                reviewHistory[requirement.id].map((entry) => (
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
                      </article>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </section>
      )}
    </section>
  );
}

export default Projects;
