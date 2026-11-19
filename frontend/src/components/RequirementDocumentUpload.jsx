import React, { useCallback, useEffect, useState } from "react";
import "./RequirementDocumentUpload.css";

const API_URL = "http://127.0.0.1:8000";
const MAX_UPLOAD_SIZE = 2 * 1024 * 1024;

const getErrorMessage = (data, fallback) => {
  if (typeof data?.detail === "string") {
    return data.detail;
  }

  if (Array.isArray(data?.detail)) {
    return data.detail
      .map((item) => item.msg || JSON.stringify(item))
      .join(", ");
  }

  return data?.message || fallback;
};

const formatDate = (value) => {
  if (!value) return "Not available";

  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString();
};

const hasContent = (value) => {
  if (Array.isArray(value)) return value.length > 0;

  if (value && typeof value === "object") {
    return Object.keys(value).length > 0;
  }

  return Boolean(value);
};

function RequirementDocumentUpload({
  projectId = 1,
  onOpenReview
}) {
  const [file, setFile] = useState(null);
  const [inputKey, setInputKey] = useState(0);

  const [documents, setDocuments] = useState([]);
  const [totalVersions, setTotalVersions] = useState(0);

  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);

  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [uploadSummary, setUploadSummary] = useState(null);

  const loadDocuments = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const response = await fetch(
        `${API_URL}/api/requirement-documents/${projectId}`
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Unable to load requirement documents.")
        );
      }

      setDocuments(
        Array.isArray(data.documents) ? data.documents : []
      );

      setTotalVersions(Number(data.total_versions) || 0);
    } catch (err) {
      setError(err.message || "Unable to load requirement documents.");
      setDocuments([]);
      setTotalVersions(0);
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    loadDocuments();
  }, [loadDocuments]);

  const handleFileChange = (event) => {
    const selectedFile = event.target.files?.[0] || null;

    setFile(selectedFile);
    setError("");
    setMessage("");
    setUploadSummary(null);
  };

  const handleUpload = async (event) => {
    event.preventDefault();

    setError("");
    setMessage("");
    setUploadSummary(null);

    if (!file) {
      setError("Please select a Markdown document.");
      return;
    }

    if (!file.name.toLowerCase().endsWith(".md")) {
      setError("Only Markdown (.md) files are supported.");
      return;
    }

    if (file.size === 0) {
      setError("The selected document is empty.");
      return;
    }

    if (file.size > MAX_UPLOAD_SIZE) {
      setError("Maximum upload size is 2 MB.");
      return;
    }

    setUploading(true);

    try {
      const formData = new FormData();
      formData.append("file", file);

      const response = await fetch(
        `${API_URL}/api/requirement-documents/upload/${projectId}`,
        {
          method: "POST",
          body: formData
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Requirement document upload failed.")
        );
      }

      setMessage(
        data.message ||
        "Requirement document uploaded and processed successfully."
      );

      setUploadSummary(data);
      setFile(null);
      setInputKey((key) => key + 1);

      await loadDocuments();
    } catch (err) {
      setError(err.message || "Requirement document upload failed.");
    } finally {
      setUploading(false);
    }
  };

  return (
    <section className="requirement-document-page">
      <div className="rdu-header">
        <div>
          <h2>Requirement Document Upload</h2>
          <p>
            Upload Markdown requirement documents and automatically
            extract requirements for review.
          </p>
        </div>

        <button
          type="button"
          className="rdu-refresh-btn"
          onClick={loadDocuments}
          disabled={loading || uploading}
        >
          {loading ? "Refreshing..." : "Refresh"}
        </button>
      </div>

      <div className="rdu-summary">
        <div className="rdu-summary-card">
          <span className="rdu-summary-label">Project ID</span>
          <strong>{projectId}</strong>
        </div>

        <div className="rdu-summary-card">
          <span className="rdu-summary-label">Documents / Versions</span>
          <strong>{documents.length} / {totalVersions}</strong>
        </div>
      </div>

      {error && (
        <div className="rdu-alert rdu-error" role="alert">
          {error}
        </div>
      )}

      {message && (
        <div className="rdu-alert rdu-success" role="status">
          {message}
        </div>
      )}

      <div className="rdu-upload-panel">
        <h3>Upload requirement document</h3>

        <p className="rdu-help-text">
          Supported format: Markdown (.md). Maximum file size: 2 MB.
          The document must use UTF-8 encoding.
        </p>

        <form onSubmit={handleUpload}>
          <label htmlFor="rdu-file">
            Select requirement document
          </label>

          <input
            key={inputKey}
            id="rdu-file"
            type="file"
            accept=".md,text/markdown"
            onChange={handleFileChange}
            disabled={uploading}
          />

          {file && (
            <div className="rdu-selected-file">
              <strong>{file.name}</strong>
              <span>
                {(file.size / 1024).toFixed(2)} KB
              </span>
            </div>
          )}

          <button
            type="submit"
            className="rdu-upload-btn"
            disabled={!file || uploading}
          >
            {uploading ? "Uploading and processing..." : "Upload and Extract"}
          </button>
        </form>
      </div>

      {uploadSummary && (
        <div className="rdu-result-panel">
          <div className="rdu-result-heading">
            <h3>Processing result</h3>
            <span className="rdu-result-status">Completed</span>
          </div>

          <p>
            <strong>File:</strong>{" "}
            {uploadSummary.upload?.file_name || file?.name || "Uploaded document"}
          </p>

          {uploadSummary.upload?.size_bytes != null && (
            <p>
              <strong>File size:</strong>{" "}
              {(uploadSummary.upload.size_bytes / 1024).toFixed(2)} KB
            </p>
          )}

          {uploadSummary.ingestion && (
            <details className="rdu-details">
              <summary>View extraction processing details</summary>
              <pre>
                {JSON.stringify(uploadSummary.ingestion, null, 2)}
              </pre>
            </details>
          )}

          <button
            type="button"
            className="rdu-review-btn"
            onClick={onOpenReview}
            disabled={!onOpenReview}
          >
            Open Requirement Review
          </button>
        </div>
      )}

      <div className="rdu-history-panel">
        <div className="rdu-history-heading">
          <div>
            <h3>Uploaded Documents and Versions</h3>
            <p>Document extraction history for this project.</p>
          </div>

          <span className="rdu-count">{totalVersions} versions</span>
        </div>

        {loading && documents.length === 0 ? (
          <p className="rdu-empty">Loading documents...</p>
        ) : documents.length === 0 ? (
          <p className="rdu-empty">
            No requirement documents found. Upload a Markdown document to begin.
          </p>
        ) : (
          <div className="rdu-document-list">
            {documents.map((document) => (
              <article
                className="rdu-document-card"
                key={`${document.source_id}-${document.version_id ?? "source"}`}
              >
                <div className="rdu-document-heading">
                  <div>
                    <h4>{document.file_name}</h4>
                    <p>
                      Source ID: {document.source_id}
                      {" · "}
                      Version: {document.version_id ?? "Not available"}
                    </p>
                  </div>

                  <span
                    className={`rdu-status rdu-status-${String(
                      document.extraction_status ||
                      document.source_status ||
                      "unknown"
                    ).toLowerCase().replace(/[^a-z0-9_-]/g, "-")}`}
                  >
                    {document.extraction_status ||
                      document.source_status ||
                      "Unknown"}
                  </span>
                </div>

                <div className="rdu-document-meta">
                <span>
                    <strong>Lines:</strong> {document.line_count ?? "N/A"}
                </span>
                <span>
                    <strong>Parser:</strong> {document.parser_version || "N/A"}
                </span>
                <span>
                    <strong>Extracted:</strong> {formatDate(document.extracted_at)}
                </span>
                </div>

                {hasContent(document.extraction_summary) && (
                  <details className="rdu-details">
                    <summary>Extraction summary</summary>
                    <pre>
                      {JSON.stringify(
                        document.extraction_summary,
                        null,
                        2
                      )}
                    </pre>
                  </details>
                )}

                {hasContent(document.warnings) && (
                  <details className="rdu-details rdu-warning-details">
                    <summary>View extraction warnings</summary>
                    <pre>
                      {JSON.stringify(document.warnings, null, 2)}
                    </pre>
                  </details>
                )}
              </article>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

export default RequirementDocumentUpload;