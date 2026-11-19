import React, { useCallback, useEffect, useState } from "react";
import "./RequirementReview.css";

const API_URL = "http://127.0.0.1:8000";

const getErrorMessage = (data, fallback) => {
  if (typeof data?.detail === "string") return data.detail;

  if (Array.isArray(data?.detail)) {
    return data.detail.map((item) => item.msg || JSON.stringify(item)).join(", ");
  }

  return data?.message || fallback;
};

function RequirementReview({ projectId = 1 }) {
  const [status, setStatus] = useState("pending");
  const [items, setItems] = useState([]);
  const [totalItems, setTotalItems] = useState(0);
  const [currentPage, setCurrentPage] = useState(1);
  const PAGE_SIZE = 100;

  const totalPages = Math.max(1, Math.ceil(totalItems / PAGE_SIZE));
  const pageOffset = (currentPage - 1) * PAGE_SIZE;
  const [selectedId, setSelectedId] = useState("");
  const [detail, setDetail] = useState(null);

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [comments, setComments] = useState("");

  const [loading, setLoading] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [importing, setImporting] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const loadReviews = useCallback(async () => {
    setLoading(true);
    setError("");
    setMessage("");

    try {
      const response = await fetch(
        `${API_URL}/api/requirement-reviews/${projectId}?status=${status}&limit=${PAGE_SIZE}&offset=${pageOffset}`
      );
      const data = await response.json();

      if (!response.ok) {
        throw new Error(getErrorMessage(data, "Unable to load reviews."));
      }

      const reviewItems = Array.isArray(data.items) ? data.items : [];
        setItems(reviewItems);
        setTotalItems(Number(data.total_items) || 0);
        setDetailReloadKey((key) => key + 1);

      setSelectedId((previous) => {
        const exists = reviewItems.some(
          (item) => String(item.extracted_item_id) === String(previous)
        );

        return exists && status === "pending"
          ? previous
          : reviewItems.length
            ? String(reviewItems[0].extracted_item_id)
            : "";
      });
    } catch (err) {
      setError(err.message || "Unable to load reviews.");
      setItems([]);
      setTotalItems(0);
      setSelectedId("");
      setDetail(null);
    } finally {
      setLoading(false);
    }
  }, [projectId, status, currentPage]);

  const loadDetail = useCallback(async (itemId) => {
    if (!itemId) {
      setDetail(null);
      return;
    }

    setDetailLoading(true);
    setError("");

    try {
      const response = await fetch(
        `${API_URL}/api/requirement-reviews/${projectId}/items/${itemId}`
      );
      const data = await response.json();

      if (!response.ok) {
        throw new Error(getErrorMessage(data, "Unable to load requirement."));
      }

      setDetail(data);
      setTitle(data.edited_title ?? data.display_title ?? "");
      setDescription(
        data.edited_description ?? data.display_description ?? ""
      );
      setComments(data.reviewer_comments || "");
    } catch (err) {
      setError(err.message || "Unable to load requirement.");
      setDetail(null);
    } finally {
      setDetailLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    loadReviews();
  }, [loadReviews]);

  const [detailReloadKey, setDetailReloadKey] = useState(0);

  useEffect(() => {
  loadDetail(selectedId);
    }, [selectedId, loadDetail, detailReloadKey]);

  const saveChanges = async () => {
    if (!detail) return;

    setSaving(true);
    setError("");
    setMessage("");

    try {
      const response = await fetch(
        `${API_URL}/api/requirement-reviews/${projectId}/items/${detail.extracted_item_id}`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            edited_title: title,
            edited_description: description,
            reviewer_comments: comments
          })
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(getErrorMessage(data, "Unable to save changes."));
      }

      setDetail(data);
      setTitle(data.edited_title ?? data.display_title ?? "");
      setDescription(
        data.edited_description ?? data.display_description ?? ""
      );
      setComments(data.reviewer_comments || "");
      setMessage("Changes saved successfully. Original extracted data remains unchanged.");

      await loadReviews();
    } catch (err) {
      setError(err.message || "Unable to save changes.");
    } finally {
      setSaving(false);
    }
  };

  const decideReview = async (decision) => {
    if (!detail) return;

    if (!reviewer.trim()) {
      setError("Please enter reviewer name before making a decision.");
      return;
    }

    const action = decision === "approved" ? "approve" : "reject";

    if (!window.confirm(`Are you sure you want to ${action} this requirement?`)) {
      return;
    }

    setSaving(true);
    setError("");
    setMessage("");

    try {
      const response = await fetch(
        `${API_URL}/api/requirement-reviews/${projectId}/items/${detail.extracted_item_id}/decision`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            decision,
            reviewed_by: reviewer.trim(),
            reviewer_comments: comments
          })
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(getErrorMessage(data, "Unable to update review status."));
      }

      setMessage(`Requirement ${decision} successfully.`);
      await loadReviews();
    } catch (err) {
      setError(err.message || "Unable to update review status.");
    } finally {
      setSaving(false);
    }
  };
    const importToRTM = async () => {
    console.log("Import button clicked");
    console.log("Detail status:", detail?.status);
    console.log("Extracted item ID:", detail?.extracted_item_id);
    
    if (!detail || detail.status !== "approved") {
      setError("Only approved requirements can be imported into RTM.");
      return;
    }

    setImporting(true);
    setError("");
    setMessage("");

    try {
      const response = await fetch(
        `${API_URL}/api/requirement-rtm-import/${projectId}/items/${detail.extracted_item_id}`,
        {
          method: "POST"
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Unable to import requirement into RTM.")
        );
      }

      setMessage(
        data.message || "Requirement imported into RTM successfully."
      );
    } catch (err) {
      setError(err.message || "Unable to import requirement into RTM.");
    } finally {
      setImporting(false);
    }
  };
  const originalFields = detail?.original_fields || {};
  const acceptanceCriteria = Array.isArray(detail?.acceptance_criteria)
    ? detail.acceptance_criteria
    : [];

  return (
    <section className="requirement-review-page">
      <div className="rr-page-header">
        <div>
          <h2>Requirement Review &amp; Approval</h2>
          <p>Review extracted requirements before adding them to RTM.</p>
        </div>

        <button
          type="button"
          className="rr-refresh-btn"
          onClick={loadReviews}
          disabled={loading || saving}
        >
          Refresh
        </button>
      </div>

      <div className="rr-status-tabs">
        {["pending", "approved", "rejected"].map((value) => (
          <button
            type="button"
            key={value}
            className={status === value ? "active" : ""}
            onClick={() => {
              setSelectedId("");
              setDetail(null);
              setCurrentPage(1);
              setStatus(value);
            }}
          >
            {value.charAt(0).toUpperCase() + value.slice(1)}
          </button>
        ))}
      </div>

      {error && <div className="rr-alert rr-error">{error}</div>}
      {message && <div className="rr-alert rr-success">{message}</div>}

      <div className="rr-workspace">
        <aside className="rr-list-panel">
          <div className="rr-panel-heading">
            <h3>{status.charAt(0).toUpperCase() + status.slice(1)} Requirements</h3>
            <span>{totalItems}</span>
          </div>

          {loading ? (
            <p className="rr-empty">Loading requirements...</p>
          ) : items.length === 0 ? (
            <p className="rr-empty">No {status} requirements found.</p>
          ) : (
            <div className="rr-item-list">
              {items.map((item) => (
                <button
                  type="button"
                  key={item.extracted_item_id}
                  className={`rr-item ${String(selectedId) === String(item.extracted_item_id) ? "selected" : ""}`}
                  onClick={() => setSelectedId(String(item.extracted_item_id))}
                >
                  <div className="rr-item-top">
                    <strong>{item.original_item_id || `Item ${item.extracted_item_id}`}</strong>
                    <span className={`rr-status rr-${item.status}`}>
                      {item.status}
                    </span>
                  </div>

                  <p>{item.display_title || item.display_description || "Untitled requirement"}</p>

                  <small>
                    {item.file_name || "Unknown document"} · {item.item_type}
                  </small>
                </button>
              ))}
            </div>
          )}
          <div className="rr-pagination">
            <button
                type="button"
                onClick={() => setCurrentPage((page) => page - 1)}
                disabled={currentPage === 1 || loading}
            >
                Previous
            </button>

            <span>
                Page {currentPage} of {totalPages}
            </span>

            <button
                type="button"
                onClick={() => setCurrentPage((page) => page + 1)}
                disabled={currentPage >= totalPages || loading}
            >
                Next
            </button>
            </div>
        </aside>

        <div className="rr-detail-panel">
          {detailLoading ? (
            <p className="rr-empty">Loading requirement details...</p>
          ) : !detail ? (
            <div className="rr-empty">
              Select a requirement from the list to review its details.
            </div>
          ) : (
            <>
              <div className="rr-detail-header">
                <div>
                  <h3>{detail.original_item_id || `Requirement ${detail.extracted_item_id}`}</h3>
                  <p>
                    {detail.file_name} · Version {detail.document_version_id} ·
                    {" "}{detail.item_type}
                  </p>
                </div>
                <span className={`rr-status rr-${detail.status}`}>
                  {detail.status}
                </span>
              </div>

              <div className="rr-source-box">
                <strong>Original extracted requirement</strong>
                <p>{detail.display_title || detail.original_title || "No title extracted."}</p>
                {detail.original_description && (
                  <p>{detail.original_description}</p>
                )}
              </div>

              <div className="rr-fields-box">
                <h4>Original extracted fields</h4>
                {Object.keys(originalFields).length > 0 ? (
                  <dl className="rr-field-list">
                    {Object.entries(originalFields).map(([key, value]) => (
                      <React.Fragment key={key}>
                        <dt>{key}</dt>
                        <dd>{typeof value === "object" ? JSON.stringify(value) : String(value ?? "")}</dd>
                      </React.Fragment>
                    ))}
                  </dl>
                ) : (
                  <p className="rr-muted">No structured fields available.</p>
                )}
              </div>

              <div className="rr-source-box">
                <strong>Source evidence</strong>
                <p>{detail.source_evidence || "No source evidence available."}</p>
                <small>
                  Section: {detail.section || "Not available"} ·
                  {" "}Lines: {detail.source_line_start ?? "?"}–{detail.source_line_end ?? "?"}
                </small>
              </div>

              {acceptanceCriteria.length > 0 && (
                <div className="rr-fields-box">
                  <h4>Acceptance Criteria</h4>
                  <ol>
                    {acceptanceCriteria.map((criterion, index) => (
                      <li key={index}>{typeof criterion === "object" ? JSON.stringify(criterion) : criterion}</li>
                    ))}
                  </ol>
                </div>
              )}

              <div className="rr-edit-box">
                <h4>Review and edit</h4>

                <label htmlFor="rr-title">Requirement title</label>
                <input
                  id="rr-title"
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  disabled={detail.status !== "pending" || saving}
                />

                <label htmlFor="rr-description">Description</label>
                <textarea
                  id="rr-description"
                  rows="4"
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                  disabled={detail.status !== "pending" || saving}
                />

                <label htmlFor="rr-reviewer">Reviewer name</label>
                <input
                  id="rr-reviewer"
                  value={reviewer}
                  onChange={(event) => setReviewer(event.target.value)}
                  placeholder="Enter reviewer name"
                  disabled={detail.status !== "pending" || saving}
                />

                <label htmlFor="rr-comments">Reviewer comments</label>
                <textarea
                  id="rr-comments"
                  rows="3"
                  value={comments}
                  onChange={(event) => setComments(event.target.value)}
                  placeholder="Add clarification or review comments"
                  disabled={detail.status !== "pending" || saving}
                />

                {detail.status === "pending" && (
                  <div className="rr-actions">
                    <button
                      type="button"
                      className="rr-save-btn"
                      onClick={saveChanges}
                      disabled={saving}
                    >
                      {saving ? "Saving..." : "Save Changes"}
                    </button>

                    <button
                      type="button"
                      className="rr-approve-btn"
                      onClick={() => decideReview("approved")}
                      disabled={saving}
                    >
                      Approve
                    </button>

                    <button
                      type="button"
                      className="rr-reject-btn"
                      onClick={() => decideReview("rejected")}
                      disabled={saving}
                    >
                      Reject
                    </button>
                  </div>
                )}
                                {detail.status === "approved" && (
                  <div className="rr-actions">
                    <button
                      type="button"
                      className="rr-save-btn"
                      onClick={importToRTM}
                      disabled={importing}
                    >
                      {importing ? "Importing..." : "Import to RTM"}
                    </button>
                  </div>
                )}
                {detail.status !== "pending" && (
                  <p className="rr-readonly-note">
                    This requirement has been reviewed and is now read-only.
                  </p>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

export default RequirementReview;
