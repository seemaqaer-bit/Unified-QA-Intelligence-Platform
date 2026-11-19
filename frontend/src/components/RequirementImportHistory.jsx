
import React, { useCallback, useEffect, useState } from "react";
import "./RequirementImportHistory.css";

const API_URL = "http://127.0.0.1:8000";
const PAGE_SIZE = 20;

const getErrorMessage = (data, fallback) => {
  if (typeof data?.detail === "string") return data.detail;

  if (Array.isArray(data?.detail)) {
    return data.detail.map((item) => item.msg).join(", ");
  }

  return data?.message || fallback;
};

const formatDate = (value) => {
  if (!value) return "—";

  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString();
};

const formatType = (value) =>
  (value || "unknown")
    .replaceAll("_", " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());

function RequirementImportHistory() {
  const [projects, setProjects] = useState([]);
  const [projectId, setProjectId] = useState("");
  const [items, setItems] = useState([]);
  const [totalItems, setTotalItems] = useState(0);

  const [itemType, setItemType] = useState("");
  const [page, setPage] = useState(1);

  const [projectsLoading, setProjectsLoading] = useState(true);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [error, setError] = useState("");

  const totalPages = Math.max(
    1,
    Math.ceil(totalItems / PAGE_SIZE)
  );

  
  const loadProjects = useCallback(async () => {
    setProjectsLoading(true);
    setError("");

    try {
      const response = await fetch(`${API_URL}/api/projects`);
      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Unable to load projects.")
        );
      }

      const projectList = Array.isArray(data.projects)
        ? data.projects
        : [];

      setProjects(projectList);

      // Find the project with the latest successful RTM import.
      const projectHistories = await Promise.all(
        projectList.map(async (project) => {
          try {
            const historyResponse = await fetch(
              `${API_URL}/api/requirement-rtm-import/${project.id}?limit=1&offset=0`
            );

            if (!historyResponse.ok) {
              return null;
            }

            const historyData = await historyResponse.json();
            const latestItem = historyData.items?.[0];

            if (!latestItem?.imported_at) {
              return null;
            }

            const importedAt = Date.parse(latestItem.imported_at);

            if (Number.isNaN(importedAt)) {
              return null;
            }

            return {
              projectId: String(project.id),
              importedAt,
            };
          } catch {
            return null;
          }
        })
      );

      const latestImportProject = projectHistories
        .filter(Boolean)
        .sort((a, b) => b.importedAt - a.importedAt)[0];

      const defaultProjectId =
        latestImportProject?.projectId ||
        (projectList.length ? String(projectList[0].id) : "");

      // Preserve the user's existing valid selection.
      setProjectId((currentId) => {
        if (
          currentId &&
          projectList.some(
            (project) => String(project.id) === String(currentId)
          )
        ) {
          return currentId;
        }

        return defaultProjectId;
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setProjectsLoading(false);
    }
  }, []);


  const loadHistory = useCallback(async () => {
    if (!projectId) {
      setItems([]);
      setTotalItems(0);
      return;
    }

    setHistoryLoading(true);
    setError("");

    try {
      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String((page - 1) * PAGE_SIZE)
      });

      if (itemType) {
        params.set("item_type", itemType);
      }

      const response = await fetch(
        `${API_URL}/api/requirement-rtm-import/${projectId}?${params}`
      );

      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Unable to load import history.")
        );
      }

      setItems(Array.isArray(data.items) ? data.items : []);
      setTotalItems(Number(data.total_items) || 0);
    } catch (err) {
      setItems([]);
      setTotalItems(0);
      setError(err.message);
    } finally {
      setHistoryLoading(false);
    }
  }, [projectId, itemType, page]);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const handleProjectChange = (event) => {
    setProjectId(event.target.value);
    setPage(1);
  };

  const handleTypeChange = (event) => {
    setItemType(event.target.value);
    setPage(1);
  };

  return (
    <section className="rtm-import-history">
      <div className="rtm-history-header">
        <div>
          <h2>RTM Import History</h2>
          <p>
            Track approved requirement items imported into the
            Requirement Traceability Matrix.
          </p>
        </div>

        <button
          type="button"
          className="rtm-refresh-button"
          onClick={loadHistory}
          disabled={projectsLoading || historyLoading}
        >
          Refresh
        </button>
      </div>

      <div className="rtm-history-filters">
        <div className="rtm-filter-group">
          <label htmlFor="rtm-project-select">Project</label>

          <select
            id="rtm-project-select"
            value={projectId}
            onChange={handleProjectChange}
            disabled={projectsLoading || projects.length === 0}
          >
            {projects.length === 0 && (
              <option value="">No projects available</option>
            )}

            {projects.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </select>
        </div>

        <div className="rtm-filter-group">
          <label htmlFor="rtm-type-select">Item Type</label>

          <select
            id="rtm-type-select"
            value={itemType}
            onChange={handleTypeChange}
          >
            <option value="">All item types</option>
            <option value="user_story">User Story</option>
            <option value="functional_requirement">
              Functional Requirement
            </option>
            <option value="non_functional_requirement">
              Non-Functional Requirement
            </option>
            <option value="business_objective">
              Business Objective
            </option>
            <option value="business_rule">Business Rule</option>
            <option value="test_case">Test Case</option>
          </select>
        </div>
      </div>

      {error && (
        <div className="rtm-history-error" role="alert">
          {error}
          <button type="button" onClick={loadHistory}>
            Retry
          </button>
        </div>
      )}

      <div className="rtm-history-summary">
        <div className="rtm-history-stat">
          <span>Total Imported Items</span>
          <strong>{totalItems}</strong>
        </div>

        <div className="rtm-history-stat">
          <span>Current Page</span>
          <strong>{page} / {totalPages}</strong>
        </div>
      </div>

      <div className="rtm-history-table-wrapper">
        <table className="rtm-history-table">
          
          <thead>
            <tr>
              <th>Import Log ID</th>
              <th>Extracted Item ID</th>
              <th>Item Type</th>
              <th>Source Item ID</th>
              <th>Review ID</th>
              <th>Source Document ID</th>
              <th>Document Version ID</th>
              <th>Destination</th>
              <th>Destination Record ID</th>
              <th>Imported By</th>
              <th>Imported At</th>
            </tr>
          </thead>

          <tbody>
            {historyLoading ? (
              <tr>
                <td colSpan="11" className="rtm-history-message">
                  Loading import history...
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan="11" className="rtm-history-message">
                  {projectId
                    ? "No imported items found for this project."
                    : "Register a project to view import history."}
                </td>
              </tr>
            ) : (
              items.map((item) => (
                <tr key={item.id}>
                  <td>{item.id ?? "—"}</td>
                  <td>{item.extracted_item_id ?? "—"}</td>
                  <td>
                    <span className="rtm-type-label">
                      {formatType(item.item_type)}
                    </span>
                  </td>
                  <td>{item.original_item_id || "—"}</td>
                  <td>{item.review_id ?? "—"}</td>
                  <td>{item.document_source_id ?? "—"}</td>
                  <td>{item.document_version_id ?? "—"}</td>
                  <td>{item.destination_table || "—"}</td>
                  <td>{item.destination_record_id ?? "—"}</td>
                  <td>{item.imported_by || "—"}</td>
                  <td>{formatDate(item.imported_at)}</td>
                </tr>
              ))
            )}
          </tbody>

        </table>
      </div>

      <div className="rtm-history-pagination">
        <span>
          Showing {items.length} of {totalItems} records
        </span>

        <div>
          <button
            type="button"
            disabled={page <= 1 || historyLoading}
            onClick={() => setPage((current) => current - 1)}
          >
            Previous
          </button>

          <span>Page {page} of {totalPages}</span>

          <button
            type="button"
            disabled={page >= totalPages || historyLoading}
            onClick={() => setPage((current) => current + 1)}
          >
            Next
          </button>
        </div>
      </div>
    </section>
  );
}

export default RequirementImportHistory;
