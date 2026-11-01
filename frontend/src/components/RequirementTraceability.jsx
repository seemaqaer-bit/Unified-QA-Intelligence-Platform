
import React, { useCallback, useEffect, useState } from "react";
import "./RequirementTraceability.css";

const API_URL = "http://127.0.0.1:8000";
const PROJECT = "Unified QA Platform";

const INITIAL_REQUIREMENT_FORM = {
  requirement_key: "",
  title: "",
  description: "",
  requirement_type: "user_story",
  priority: "medium"
};

const INITIAL_AC_FORM = {
  criterion_key: "",
  description: ""
};

function RequirementTraceability() {
  const [coverage, setCoverage] = useState(null);
  const [requirements, setRequirements] = useState([]);
  const [testCases, setTestCases] = useState([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Requirement form states
  const [showRequirementForm, setShowRequirementForm] = useState(false);
  const [requirementForm, setRequirementForm] = useState(
    INITIAL_REQUIREMENT_FORM
  );
  const [savingRequirement, setSavingRequirement] = useState(false);
  const [formMessage, setFormMessage] = useState("");

  // Acceptance criteria states
  const [selectedRequirementId, setSelectedRequirementId] = useState("");
  const [acceptanceCriteria, setAcceptanceCriteria] = useState([]);
  const [showACForm, setShowACForm] = useState(false);
  const [acForm, setACForm] = useState(INITIAL_AC_FORM);
  const [savingAC, setSavingAC] = useState(false);
  const [acLoading, setACLoading] = useState(false);
  const [acMessage, setACMessage] = useState("");

  // Common API error handler
  const getErrorMessage = (data, fallback) => {
    const detail = data?.detail;

    if (Array.isArray(detail)) {
      return detail.map((item) => item.msg).join(", ");
    }

    return detail || fallback;
  };

  // Get requirement database ID
  const getRequirementId = (item) => {
    return item.id ?? item.requirement_id;
  };

  // Load RTM dashboard data
  const loadRTMData = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const params = new URLSearchParams({
        project: PROJECT
      });

      const [
        coverageResponse,
        requirementsResponse,
        testCasesResponse
      ] = await Promise.all([
        fetch(`${API_URL}/api/rtm/coverage?${params}`),
        fetch(`${API_URL}/api/rtm/requirements?${params}`),
        fetch(`${API_URL}/api/rtm/test-cases?${params}`)
      ]);

      if (!coverageResponse.ok) {
        throw new Error("Unable to load requirement coverage.");
      }

      if (!requirementsResponse.ok) {
        throw new Error("Unable to load requirements.");
      }

      if (!testCasesResponse.ok) {
        throw new Error("Unable to load test cases.");
      }

      const [
        coverageData,
        requirementsData,
        testCasesData
      ] = await Promise.all([
        coverageResponse.json(),
        requirementsResponse.json(),
        testCasesResponse.json()
      ]);

      const requirementList = requirementsData.requirements || [];

      setCoverage(coverageData);
      setRequirements(requirementList);
      setTestCases(testCasesData.test_cases || []);

      // Select the first requirement automatically
      setSelectedRequirementId((previous) => {
        if (
          previous &&
          requirementList.some(
            (item) => String(getRequirementId(item)) === String(previous)
          )
        ) {
          return previous;
        }

        return requirementList.length > 0
          ? String(getRequirementId(requirementList[0]))
          : "";
      });

    } catch (err) {
      setError(err.message || "Unable to load RTM data.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRTMData();
  }, [loadRTMData]);

  // Load acceptance criteria for selected requirement
  const loadAcceptanceCriteria = useCallback(async (requirementId) => {
    if (!requirementId) {
      setAcceptanceCriteria([]);
      return;
    }

    setACLoading(true);
    setACMessage("");

    try {
      const response = await fetch(
        `${API_URL}/api/rtm/acceptance-criteria/${requirementId}`
      );

      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Unable to load acceptance criteria.")
        );
      }

      setAcceptanceCriteria(
        Array.isArray(data)
          ? data
          : data.acceptance_criteria || []
      );

    } catch (err) {
      setACMessage(err.message);
      setAcceptanceCriteria([]);
    } finally {
      setACLoading(false);
    }
  }, []);

  // Load criteria whenever selected requirement changes
  useEffect(() => {
    loadAcceptanceCriteria(selectedRequirementId);
  }, [selectedRequirementId, loadAcceptanceCriteria]);

  // Requirement form change
  const handleRequirementChange = (e) => {
    const { name, value } = e.target;

    setRequirementForm((previous) => ({
      ...previous,
      [name]: value
    }));
  };

  // Create requirement
  const handleAddRequirement = async (e) => {
    e.preventDefault();

    setSavingRequirement(true);
    setFormMessage("");

    try {
      const payload = {
        project: PROJECT,
        requirement_key: requirementForm.requirement_key.trim(),
        title: requirementForm.title.trim(),
        description: requirementForm.description.trim() || null,
        requirement_type: requirementForm.requirement_type,
        priority: requirementForm.priority
      };

      if (!payload.requirement_key || !payload.title) {
        throw new Error("Requirement ID and title are required.");
      }

      const response = await fetch(`${API_URL}/api/rtm/requirements`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify(payload)
      });

      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Unable to create requirement.")
        );
      }

      setRequirementForm(INITIAL_REQUIREMENT_FORM);
      setFormMessage("Requirement created successfully.");
      setShowRequirementForm(false);

      await loadRTMData();

    } catch (err) {
      setFormMessage(err.message);
    } finally {
      setSavingRequirement(false);
    }
  };

  // Cancel requirement form
  const handleCancelRequirement = () => {
    setShowRequirementForm(false);
    setRequirementForm(INITIAL_REQUIREMENT_FORM);
    setFormMessage("");
  };

  // Acceptance criteria form change
  const handleACChange = (e) => {
    const { name, value } = e.target;

    setACForm((previous) => ({
      ...previous,
      [name]: value
    }));
  };

  // Create acceptance criteria
  const handleAddAcceptanceCriteria = async (e) => {
    e.preventDefault();

    if (!selectedRequirementId) {
      setACMessage("Please select a requirement.");
      return;
    }

    setSavingAC(true);
    setACMessage("");

    try {
      const payload = {
        requirement_id: Number(selectedRequirementId),
        criterion_key: acForm.criterion_key.trim(),
        description: acForm.description.trim()
      };

      if (!payload.criterion_key || !payload.description) {
        throw new Error("AC ID and description are required.");
      }

      const response = await fetch(
        `${API_URL}/api/rtm/acceptance-criteria`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify(payload)
        }
      );

      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Unable to create acceptance criteria.")
        );
      }

      setACForm(INITIAL_AC_FORM);
      setShowACForm(false);
      setACMessage("Acceptance criteria added successfully.");

      await loadAcceptanceCriteria(selectedRequirementId);
      await loadRTMData();

    } catch (err) {
      setACMessage(err.message);
    } finally {
      setSavingAC(false);
    }
  };

  // Cancel acceptance criteria form
  const handleCancelAC = () => {
    setShowACForm(false);
    setACForm(INITIAL_AC_FORM);
    setACMessage("");
  };

  // Format status text
  const formatStatus = (status) => {
    if (!status) return "Unknown";

    return status
      .replaceAll("_", " ")
      .replace(/\b\w/g, (letter) => letter.toUpperCase());
  };

  const selectedRequirement = requirements.find(
    (item) =>
      String(getRequirementId(item)) === String(selectedRequirementId)
  );

  if (loading && !coverage) {
    return (
      <section className="rtm-section">
        <p>Loading Requirement Traceability Matrix...</p>
      </section>
    );
  }

  return (
    <section className="rtm-section">

      {/* Header */}
      <div className="rtm-header">
        <div>
          <h2>Requirement Traceability Matrix</h2>
          <p>
            Manage requirements, acceptance criteria, test cases and coverage.
          </p>
        </div>

        <div className="rtm-header-actions">
          <button
            type="button"
            onClick={loadRTMData}
            disabled={loading}
          >
            {loading ? "Refreshing..." : "Refresh RTM"}
          </button>

          <button
            type="button"
            onClick={() => {
              setShowRequirementForm((previous) => !previous);
              setFormMessage("");
            }}
          >
            + Add Requirement
          </button>
        </div>
      </div>

      {/* Dashboard error */}
      {error && (
        <div className="rtm-error">
          {error}
          <button type="button" onClick={loadRTMData}>
            Retry
          </button>
        </div>
      )}

      {/* Add Requirement */}
      {showRequirementForm && (
        <div className="rtm-card">
          <h3>Add New Requirement</h3>

          <form onSubmit={handleAddRequirement}>
            <div className="rtm-form-grid">
              <input
                type="text"
                name="requirement_key"
                placeholder="Requirement ID (e.g. REQ-003)"
                value={requirementForm.requirement_key}
                onChange={handleRequirementChange}
                required
                maxLength={100}
              />

              <input
                type="text"
                name="title"
                placeholder="Requirement Title"
                value={requirementForm.title}
                onChange={handleRequirementChange}
                required
                maxLength={255}
              />

              <select
                name="requirement_type"
                value={requirementForm.requirement_type}
                onChange={handleRequirementChange}
              >
                <option value="epic">Epic</option>
                <option value="feature">Feature</option>
                <option value="user_story">User Story</option>
                <option value="pbi">PBI</option>
                <option value="brd">BRD</option>
                <option value="frd">FRD</option>
                <option value="other">Other</option>
              </select>

              <select
                name="priority"
                value={requirementForm.priority}
                onChange={handleRequirementChange}
              >
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="critical">Critical</option>
              </select>
            </div>

            <textarea
              name="description"
              placeholder="Requirement Description"
              value={requirementForm.description}
              onChange={handleRequirementChange}
              rows={4}
            />

            {formMessage && (
              <p className="rtm-form-message">{formMessage}</p>
            )}

            <div className="rtm-form-actions">
              <button type="submit" disabled={savingRequirement}>
                {savingRequirement ? "Saving..." : "Save Requirement"}
              </button>

              <button
                type="button"
                className="rtm-cancel-button"
                onClick={handleCancelRequirement}
                disabled={savingRequirement}
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Coverage Summary */}
      {coverage && (
        <>
          <div className="rtm-summary-grid">
            <div className="rtm-summary-card">
              <span>Total Requirements</span>
              <strong>{coverage.summary?.total_requirements ?? 0}</strong>
            </div>

            <div className="rtm-summary-card">
              <span>Fully Covered</span>
              <strong>{coverage.summary?.fully_covered ?? 0}</strong>
            </div>

            <div className="rtm-summary-card">
              <span>Partially Covered</span>
              <strong>{coverage.summary?.partially_covered ?? 0}</strong>
            </div>

            <div className="rtm-summary-card">
              <span>Uncovered</span>
              <strong>{coverage.summary?.uncovered ?? 0}</strong>
            </div>

            <div className="rtm-summary-card">
              <span>Coverage</span>
              <strong>
                {coverage.summary?.coverage_percentage ?? 0}%
              </strong>
            </div>
          </div>

          {/* Requirement Coverage */}
          <div className="rtm-card">
            <h3>Requirement Coverage</h3>

            <div className="rtm-table-wrapper">
              <table>
                <thead>
                  <tr>
                    <th>Requirement ID</th>
                    <th>Title</th>
                    <th>Priority</th>
                    <th>Acceptance Criteria</th>
                    <th>Coverage Status</th>
                  </tr>
                </thead>

                <tbody>
                  {coverage.requirements?.length > 0 ? (
                    coverage.requirements.map((item) => (
                      <tr key={item.requirement_id}>
                        <td>{item.requirement_key}</td>
                        <td>{item.title}</td>
                        <td>{formatStatus(item.priority)}</td>
                        <td>
                          {item.covered_acceptance_criteria}/
                          {item.total_acceptance_criteria}
                        </td>
                        <td>
                          <span
                            className={`rtm-status rtm-status-${item.coverage_status}`}
                          >
                            {formatStatus(item.coverage_status)}
                          </span>
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan="5">No requirements found.</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {/* Requirements List */}
      <div className="rtm-card">
        <h3>Requirements ({requirements.length})</h3>
        <p>Requirements currently registered in this project.</p>

        <div className="rtm-table-wrapper">
          <table>
            <thead>
              <tr>
                <th>Requirement ID</th>
                <th>Title</th>
                <th>Type</th>
                <th>Priority</th>
              </tr>
            </thead>

            <tbody>
              {requirements.length > 0 ? (
                requirements.map((item) => (
                  <tr key={getRequirementId(item)}>
                    <td>{item.requirement_key}</td>
                    <td>{item.title}</td>
                    <td>{formatStatus(item.requirement_type)}</td>
                    <td>{formatStatus(item.priority)}</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan="4">No requirements available.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Acceptance Criteria Management */}
      <div className="rtm-card">
        <div className="rtm-ac-header">
          <div>
            <h3>Acceptance Criteria Management</h3>
            <p>
              Add and manage acceptance criteria for each requirement.
            </p>
          </div>

          <button
            type="button"
            onClick={() => {
              setShowACForm((previous) => !previous);
              setACMessage("");
            }}
            disabled={!selectedRequirementId}
          >
            + Add Acceptance Criteria
          </button>
        </div>

        {/* Requirement Selection */}
        <div className="rtm-ac-selector">
          <label htmlFor="rtm-requirement-select">
            Select Requirement
          </label>

          <select
            id="rtm-requirement-select"
            value={selectedRequirementId}
            onChange={(e) => {
              setSelectedRequirementId(e.target.value);
              setShowACForm(false);
              setACMessage("");
              setACForm(INITIAL_AC_FORM);
            }}
          >
            <option value="">Select a requirement</option>

            {requirements.map((item) => (
              <option
                key={getRequirementId(item)}
                value={getRequirementId(item)}
              >
                {item.requirement_key} - {item.title}
              </option>
            ))}
          </select>
        </div>

        {selectedRequirement && (
          <p className="rtm-selected-requirement">
            Selected: <strong>{selectedRequirement.requirement_key}</strong>
            {" - "}
            {selectedRequirement.title}
          </p>
        )}

        {/* Add AC Form */}
        {showACForm && (
          <form
            className="rtm-ac-form"
            onSubmit={handleAddAcceptanceCriteria}
          >
            <h4>Add Acceptance Criteria</h4>

            <div className="rtm-form-grid">
              <input
                type="text"
                name="criterion_key"
                placeholder="AC ID (e.g. AC-003)"
                value={acForm.criterion_key}
                onChange={handleACChange}
                required
                maxLength={100}
              />

              <textarea
                name="description"
                placeholder="Acceptance Criteria Description"
                value={acForm.description}
                onChange={handleACChange}
                required
                rows={3}
              />
            </div>

            {acMessage && (
              <p className="rtm-form-message">{acMessage}</p>
            )}

            <div className="rtm-form-actions">
              <button type="submit" disabled={savingAC}>
                {savingAC ? "Saving..." : "Save Acceptance Criteria"}
              </button>

              <button
                type="button"
                className="rtm-cancel-button"
                onClick={handleCancelAC}
                disabled={savingAC}
              >
                Cancel
              </button>
            </div>
          </form>
        )}

        {!showACForm && acMessage && (
          <p className="rtm-form-message">{acMessage}</p>
        )}

        {/* AC List */}
        <div className="rtm-ac-list">
          <h4>
            Acceptance Criteria ({acceptanceCriteria.length})
          </h4>

          {acLoading ? (
            <p>Loading acceptance criteria...</p>
          ) : !selectedRequirementId ? (
            <p>Please select a requirement.</p>
          ) : acceptanceCriteria.length > 0 ? (
            <div className="rtm-table-wrapper">
              <table>
                <thead>
                  <tr>
                    <th>AC ID</th>
                    <th>Description</th>
                  </tr>
                </thead>

                <tbody>
                  {acceptanceCriteria.map((item) => (
                    <tr key={item.id ?? item.acceptance_criteria_id}>
                      <td>
                        {item.criterion_key}
                      </td>
                      <td>
                        {item.description}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p>No acceptance criteria added for this requirement yet.</p>
          )}
        </div>
      </div>

      {/* Test Cases */}
      <div className="rtm-card">
        <h3>Test Cases ({testCases.length})</h3>
        <p>Test cases currently registered in this project.</p>

        <div className="rtm-table-wrapper">
          <table>
            <thead>
              <tr>
                <th>Test Case ID</th>
                <th>Title</th>
                <th>Scenario Type</th>
              </tr>
            </thead>

            <tbody>
              {testCases.length > 0 ? (
                testCases.map((item) => (
                  <tr key={item.id}>
                    <td>{item.test_case_key}</td>
                    <td>{item.title}</td>
                    <td>{formatStatus(item.scenario_type)}</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan="3">No test cases available.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

    </section>
  );
}

export default RequirementTraceability;
