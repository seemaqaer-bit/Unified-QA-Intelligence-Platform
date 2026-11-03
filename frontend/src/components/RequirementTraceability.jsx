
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

const INITIAL_TEST_CASE_FORM = {
  test_case_key: "",
  title: "",
  scenario_type: "positive",
  steps: "",
  expected_result: ""
};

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

const getArray = (data, keys = []) => {
  if (Array.isArray(data)) return data;

  for (const key of keys) {
    if (Array.isArray(data?.[key])) {
      return data[key];
    }
  }

  return [];
};

function RequirementTraceability() {
  // Main data
  const [coverage, setCoverage] = useState(null);
  const [requirements, setRequirements] = useState([]);
  const [testCases, setTestCases] = useState([]);
  const [acceptanceCriteria, setAcceptanceCriteria] = useState([]);

  // Requirement form
  const [showRequirementForm, setShowRequirementForm] = useState(false);
  const [requirementForm, setRequirementForm] = useState(
    INITIAL_REQUIREMENT_FORM
  );
  const [savingRequirement, setSavingRequirement] = useState(false);
  const [requirementMessage, setRequirementMessage] = useState("");

  // Acceptance Criteria
  const [selectedRequirementId, setSelectedRequirementId] = useState("");
  const [criterionKey, setCriterionKey] = useState("");
  const [criterionDescription, setCriterionDescription] = useState("");
  const [savingCriterion, setSavingCriterion] = useState(false);
  const [criterionMessage, setCriterionMessage] = useState("");

  // Test Case form
  const [showTestCaseForm, setShowTestCaseForm] = useState(false);
  const [testCaseForm, setTestCaseForm] = useState(
    INITIAL_TEST_CASE_FORM
  );
  const [savingTestCase, setSavingTestCase] = useState(false);
  const [testCaseMessage, setTestCaseMessage] = useState("");

  // Requirement-Test Case Mapping
  const [mappings, setMappings] = useState([]);
  const [mappingRequirementId, setMappingRequirementId] = useState("");
  const [mappingAcceptanceCriteriaId, setMappingAcceptanceCriteriaId] =
    useState("");
  const [mappingTestCaseId, setMappingTestCaseId] = useState("");
  const [mappingAcceptanceCriteria, setMappingAcceptanceCriteria] =
    useState([]);
  const [savingMapping, setSavingMapping] = useState(false);
  const [mappingMessage, setMappingMessage] = useState("");

  // General state
  const [loading, setLoading] = useState(false);
  const [pageError, setPageError] = useState("");

  const getRequirementId = (item) =>
    item?.id ?? item?.requirement_id;

  const getTestCaseId = (item) =>
    item?.id ?? item?.test_case_id;

  // Load main RTM data
  const loadRTMData = useCallback(async () => {
    setLoading(true);
    setPageError("");

    try {
      const [coverageResponse, requirementResponse, testCaseResponse] =
        await Promise.all([
          fetch(
            `${API_URL}/api/rtm/coverage?project=${encodeURIComponent(PROJECT)}`
          ),
          fetch(
            `${API_URL}/api/rtm/requirements?project=${encodeURIComponent(PROJECT)}`
          ),
          fetch(
            `${API_URL}/api/rtm/test-cases?project=${encodeURIComponent(PROJECT)}`
          )
        ]);

      const coverageData = await coverageResponse.json();
      const requirementData = await requirementResponse.json();
      const testCaseData = await testCaseResponse.json();

      if (!coverageResponse.ok) {
        throw new Error(
          getErrorMessage(coverageData, "Unable to load RTM coverage.")
        );
      }

      if (!requirementResponse.ok) {
        throw new Error(
          getErrorMessage(requirementData, "Unable to load requirements.")
        );
      }

      if (!testCaseResponse.ok) {
        throw new Error(
          getErrorMessage(testCaseData, "Unable to load test cases.")
        );
      }

      const requirementList = getArray(requirementData, [
        "requirements",
        "items"
      ]);

      const testCaseList = getArray(testCaseData, [
        "test_cases",
        "items"
      ]);

      setCoverage(coverageData);
      setRequirements(requirementList);
      setTestCases(testCaseList);

      setSelectedRequirementId((previous) => {
        const exists = requirementList.some(
          (item) =>
            String(getRequirementId(item)) === String(previous)
        );

        if (exists) return previous;

        return requirementList.length
          ? String(getRequirementId(requirementList[0]))
          : "";
      });

      setMappingRequirementId((previous) => {
        const exists = requirementList.some(
          (item) =>
            String(getRequirementId(item)) === String(previous)
        );

        if (exists) return previous;

        return requirementList.length
          ? String(getRequirementId(requirementList[0]))
          : "";
      });

    } catch (error) {
      setPageError(error.message || "Unable to load RTM data.");
    } finally {
      setLoading(false);
    }
  }, []);

  // Load Acceptance Criteria for the main AC section
  const loadAcceptanceCriteria = useCallback(async () => {
    if (!selectedRequirementId) {
      setAcceptanceCriteria([]);
      return;
    }

    try {
      const response = await fetch(
        `${API_URL}/api/rtm/acceptance-criteria/${selectedRequirementId}`
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Unable to load acceptance criteria.")
        );
      }

      setAcceptanceCriteria(
        getArray(data, ["acceptance_criteria", "items"])
      );
    } catch (error) {
      setCriterionMessage(error.message);
      setAcceptanceCriteria([]);
    }
  }, [selectedRequirementId]);

  // Load all existing mappings
  const loadMappings = useCallback(async () => {
  try {
    const response = await fetch(
      `${API_URL}/api/rtm/mappings?project=${encodeURIComponent(PROJECT)}`
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        getErrorMessage(data, "Unable to load mappings.")
      );
    }

    setMappings(data.mappings || []);
  } catch (error) {
    setMappingMessage(error.message);
  }
}, []);

  // Load Acceptance Criteria for the mapping section
  const loadMappingAcceptanceCriteria = useCallback(async () => {
    if (!mappingRequirementId) {
      setMappingAcceptanceCriteria([]);
      return;
    }

    try {
      const response = await fetch(
        `${API_URL}/api/rtm/acceptance-criteria/${mappingRequirementId}?project=${encodeURIComponent(PROJECT)}`
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Unable to load mapping acceptance criteria.")
        );
      }

      setMappingAcceptanceCriteria(
        getArray(data, ["acceptance_criteria", "items"])
      );

      setMappingAcceptanceCriteriaId("");
    } catch (error) {
      setMappingAcceptanceCriteria([]);
      setMappingMessage(error.message);
    }
  }, [mappingRequirementId]);

  // Initial loading
  useEffect(() => {
    loadRTMData();
    loadMappings();
  }, [loadRTMData, loadMappings]);

  useEffect(() => {
    loadAcceptanceCriteria();
  }, [loadAcceptanceCriteria]);

  useEffect(() => {
    loadMappingAcceptanceCriteria();
  }, [loadMappingAcceptanceCriteria]);

  // Requirement handlers
  const handleRequirementChange = (e) => {
    const { name, value } = e.target;

    setRequirementForm((previous) => ({
      ...previous,
      [name]: value
    }));
  };

  const handleAddRequirement = async (e) => {
    e.preventDefault();

    setSavingRequirement(true);
    setRequirementMessage("");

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

      const response = await fetch(
        `${API_URL}/api/rtm/requirements`,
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
          getErrorMessage(data, "Unable to create requirement.")
        );
      }

      setRequirementForm(INITIAL_REQUIREMENT_FORM);
      setShowRequirementForm(false);
      setRequirementMessage("Requirement created successfully.");

      await loadRTMData();
    } catch (error) {
      setRequirementMessage(error.message);
    } finally {
      setSavingRequirement(false);
    }
  };

  // Acceptance Criteria handlers
  const handleAddAcceptanceCriteria = async (e) => {
    e.preventDefault();

    setSavingCriterion(true);
    setCriterionMessage("");

    try {
      if (!selectedRequirementId) {
        throw new Error("Please select a requirement.");
      }

      if (!criterionKey.trim() || !criterionDescription.trim()) {
        throw new Error("Criterion ID and description are required.");
      }

      const payload = {
        requirement_id: Number(selectedRequirementId),
        criterion_key: criterionKey.trim(),
        description: criterionDescription.trim()
      };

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

      setCriterionKey("");
      setCriterionDescription("");
      setCriterionMessage("Acceptance criteria created successfully.");

      await loadAcceptanceCriteria();
      await loadRTMData();
    } catch (error) {
      setCriterionMessage(error.message);
    } finally {
      setSavingCriterion(false);
    }
  };

  // Test Case handlers
  const handleTestCaseChange = (e) => {
    const { name, value } = e.target;

    setTestCaseForm((previous) => ({
      ...previous,
      [name]: value
    }));
  };

  const handleAddTestCase = async (e) => {
    e.preventDefault();

    setSavingTestCase(true);
    setTestCaseMessage("");

    try {
      const payload = {
        project: PROJECT,
        test_case_key: testCaseForm.test_case_key.trim(),
        title: testCaseForm.title.trim(),
        scenario_type: testCaseForm.scenario_type,
        steps: testCaseForm.steps.trim() || null,
        expected_result: testCaseForm.expected_result.trim() || null
      };

      if (!payload.test_case_key || !payload.title) {
        throw new Error("Test Case ID and title are required.");
      }

      const response = await fetch(
        `${API_URL}/api/rtm/test-cases`,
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
          getErrorMessage(data, "Unable to create test case.")
        );
      }

      setTestCaseForm(INITIAL_TEST_CASE_FORM);
      setShowTestCaseForm(false);
      setTestCaseMessage("Test case created successfully.");

      await loadRTMData();
    } catch (error) {
      setTestCaseMessage(error.message);
    } finally {
      setSavingTestCase(false);
    }
  };

  // Create Requirement-Test Case Mapping
  const handleAddMapping = async (e) => {
    e.preventDefault();

    setSavingMapping(true);
    setMappingMessage("");

    try {
      if (!mappingRequirementId || !mappingTestCaseId) {
        throw new Error("Please select a requirement and test case.");
      }

      const payload = {
        requirement_id: Number(mappingRequirementId),
        acceptance_criteria_id: mappingAcceptanceCriteriaId
          ? Number(mappingAcceptanceCriteriaId)
          : null,
        test_case_id: Number(mappingTestCaseId)
      };

      const response = await fetch(
        `${API_URL}/api/rtm/mappings`,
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
          getErrorMessage(data, "Unable to create mapping.")
        );
      }

      setMappingAcceptanceCriteriaId("");
      setMappingTestCaseId("");
      setMappingMessage("Test case mapped successfully.");

      await Promise.all([
        loadMappings(),
        loadRTMData()
      ]);

    } catch (error) {
      setMappingMessage(error.message);
    } finally {
      setSavingMapping(false);
    }
  };

  const summary = coverage?.summary || {};
  const testCaseSummary = coverage?.test_case_summary || {};

  const coverageRequirements = Array.isArray(coverage?.requirements)
    ? coverage.requirements
    : [];

  const getStatusLabel = (status) => {
    if (status === "fully_covered") return "Fully Covered";
    if (status === "partially_covered") return "Partially Covered";
    if (status === "uncovered") return "Uncovered";

    return status || "Not Available";
  };

  const getScenarioLabel = (scenario) => {
    const labels = {
      positive: "Positive",
      negative: "Negative",
      boundary: "Boundary",
      api: "API",
      integration: "Integration",
      other: "Other"
    };

    return labels[scenario] || scenario || "Other";
  };

  return (
    <section className="rtm-section">

      {/* Header */}
      <div className="rtm-header">
        <div>
          <h2>Requirement Traceability Matrix</h2>
          <p>
            Manage requirements, acceptance criteria, test cases and
            requirement coverage.
          </p>
          <small>Project: {PROJECT}</small>
        </div>

        <div className="rtm-header-actions">
          <button
            type="button"
            className="rtm-secondary-btn"
            onClick={() => {
              loadRTMData();
              loadMappings();
            }}
            disabled={loading}
          >
            {loading ? "Refreshing..." : "Refresh RTM"}
          </button>

          <button
            type="button"
            className="rtm-primary-btn"
            onClick={() => {
              setShowRequirementForm((previous) => !previous);
              setRequirementMessage("");
            }}
          >
            {showRequirementForm ? "Close Form" : "+ Add Requirement"}
          </button>
        </div>
      </div>

      {pageError && (
        <div className="rtm-error">{pageError}</div>
      )}

      {/* Coverage Summary */}
      <div className="rtm-summary-grid">
        <div className="rtm-summary-card">
          <span>Total Requirements</span>
          <strong>{summary.total_requirements ?? 0}</strong>
        </div>

        <div className="rtm-summary-card">
          <span>Fully Covered</span>
          <strong>{summary.fully_covered ?? 0}</strong>
        </div>

        <div className="rtm-summary-card">
          <span>Partially Covered</span>
          <strong>{summary.partially_covered ?? 0}</strong>
        </div>

        <div className="rtm-summary-card">
          <span>Uncovered</span>
          <strong>{summary.uncovered ?? 0}</strong>
        </div>

        <div className="rtm-summary-card">
          <span>Requirement Coverage</span>
          <strong>{summary.coverage_percentage ?? 0}%</strong>
        </div>
      </div>

      <p className="rtm-coverage-note">
        Coverage formula: Fully covered requirements / Total requirements ×
        100. Partially covered requirements are not counted as fully covered.
      </p>

      {/* Add Requirement */}
      {showRequirementForm && (
        <div className="rtm-card">
          <h3>Add Requirement</h3>

          <form
            className="rtm-form-grid"
            onSubmit={handleAddRequirement}
          >
            <input
              name="requirement_key"
              placeholder="Requirement ID (e.g. REQ-003)"
              value={requirementForm.requirement_key}
              onChange={handleRequirementChange}
              required
            />

            <input
              name="title"
              placeholder="Requirement title"
              value={requirementForm.title}
              onChange={handleRequirementChange}
              required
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
              <option value="low">Low Priority</option>
              <option value="medium">Medium Priority</option>
              <option value="high">High Priority</option>
              <option value="critical">Critical Priority</option>
            </select>

            <textarea
              className="rtm-full-width"
              name="description"
              placeholder="Requirement description"
              rows="3"
              value={requirementForm.description}
              onChange={handleRequirementChange}
            />

            <div className="rtm-full-width rtm-form-actions">
              <button
                type="submit"
                className="rtm-primary-btn"
                disabled={savingRequirement}
              >
                {savingRequirement ? "Saving..." : "Save Requirement"}
              </button>
            </div>
          </form>

          {requirementMessage && (
            <p className="rtm-message">{requirementMessage}</p>
          )}
        </div>
      )}

      {/* Requirements Table */}
      <div className="rtm-card">
        <h3>Requirements</h3>

        <div className="rtm-table-wrapper">
          <table>
            <thead>
              <tr>
                <th>Requirement ID</th>
                <th>Title</th>
                <th>Type</th>
                <th>Priority</th>
                <th>Acceptance Criteria</th>
                <th>Coverage Status</th>
              </tr>
            </thead>

            <tbody>
              {coverageRequirements.length > 0 ? (
                coverageRequirements.map((item) => {
                  const fullRequirement = requirements.find(
                    (req) =>
                      String(getRequirementId(req)) ===
                      String(item.requirement_id)
                  );

                  return (
                    <tr key={item.requirement_id}>
                      <td>{item.requirement_key}</td>
                      <td>{item.title}</td>
                      <td>
                        {fullRequirement?.requirement_type || "—"}
                      </td>
                      <td>{item.priority || "—"}</td>
                      <td>
                        {item.covered_acceptance_criteria ?? 0}/
                        {item.total_acceptance_criteria ?? 0}
                      </td>
                      <td>
                        <span
                          className={`rtm-status rtm-status-${item.coverage_status}`}
                        >
                          {getStatusLabel(item.coverage_status)}
                        </span>
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan="6">No requirements found.</td>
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
            <p>Select a requirement to manage its acceptance criteria.</p>
          </div>

          <select
            className="rtm-ac-selector"
            value={selectedRequirementId}
            onChange={(e) => {
              setSelectedRequirementId(e.target.value);
              setCriterionMessage("");
            }}
          >
            {requirements.length === 0 && (
              <option value="">No requirements available</option>
            )}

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

        {selectedRequirementId && (
          <>
            <form
              className="rtm-ac-form"
              onSubmit={handleAddAcceptanceCriteria}
            >
              <input
                placeholder="Criterion ID (e.g. AC-003)"
                value={criterionKey}
                onChange={(e) => setCriterionKey(e.target.value)}
                required
              />

              <textarea
                placeholder="Acceptance criteria description"
                rows="2"
                value={criterionDescription}
                onChange={(e) => setCriterionDescription(e.target.value)}
                required
              />

              <button
                type="submit"
                className="rtm-primary-btn"
                disabled={savingCriterion}
              >
                {savingCriterion ? "Saving..." : "Add Acceptance Criteria"}
              </button>
            </form>

            {criterionMessage && (
              <p className="rtm-message">{criterionMessage}</p>
            )}

            <div className="rtm-ac-list">
              <h4>Acceptance Criteria List</h4>

              {acceptanceCriteria.length > 0 ? (
                <div className="rtm-table-wrapper">
                  <table>
                    <thead>
                      <tr>
                        <th>Criterion ID</th>
                        <th>Description</th>
                      </tr>
                    </thead>

                    <tbody>
                      {acceptanceCriteria.map((item) => (
                        <tr
                          key={item.id ?? item.acceptance_criteria_id}
                        >
                          <td>{item.criterion_key}</td>
                          <td>{item.description}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p>No acceptance criteria found for this requirement.</p>
              )}
            </div>
          </>
        )}
      </div>

      {/* Test Case Management */}
      <div className="rtm-card">
        <div className="rtm-ac-header">
          <div>
            <h3>Test Case Management</h3>
            <p>
              Create and manage positive, negative, boundary, API and
              integration test cases.
            </p>
          </div>

          <button
            type="button"
            className="rtm-primary-btn"
            onClick={() => {
              setShowTestCaseForm((previous) => !previous);
              setTestCaseMessage("");
            }}
          >
            {showTestCaseForm ? "Close Form" : "+ Add Test Case"}
          </button>
        </div>

        {showTestCaseForm && (
          <form
            className="rtm-form-grid rtm-test-case-form"
            onSubmit={handleAddTestCase}
          >
            <input
              name="test_case_key"
              placeholder="Test Case ID (e.g. TC-003)"
              value={testCaseForm.test_case_key}
              onChange={handleTestCaseChange}
              required
            />

            <input
              name="title"
              placeholder="Test case title"
              value={testCaseForm.title}
              onChange={handleTestCaseChange}
              required
            />

            <select
              name="scenario_type"
              value={testCaseForm.scenario_type}
              onChange={handleTestCaseChange}
            >
              <option value="positive">Positive</option>
              <option value="negative">Negative</option>
              <option value="boundary">Boundary</option>
              <option value="api">API</option>
              <option value="integration">Integration</option>
              <option value="other">Other</option>
            </select>

            <textarea
              className="rtm-full-width"
              name="steps"
              placeholder="Test steps"
              rows="3"
              value={testCaseForm.steps}
              onChange={handleTestCaseChange}
            />

            <textarea
              className="rtm-full-width"
              name="expected_result"
              placeholder="Expected result"
              rows="3"
              value={testCaseForm.expected_result}
              onChange={handleTestCaseChange}
            />

            <div className="rtm-full-width rtm-form-actions">
              <button
                type="submit"
                className="rtm-primary-btn"
                disabled={savingTestCase}
              >
                {savingTestCase ? "Saving..." : "Save Test Case"}
              </button>
            </div>
          </form>
        )}

        {testCaseMessage && (
          <p className="rtm-message">{testCaseMessage}</p>
        )}

        <div className="rtm-test-case-summary">
          <div>
            <span>Total Test Cases</span>
            <strong>
              {testCaseSummary.total_test_cases ?? testCases.length}
            </strong>
          </div>

          <div>
            <span>Mapped Test Cases</span>
            <strong>{testCaseSummary.mapped_test_cases ?? 0}</strong>
          </div>

          <div>
            <span>Unmapped Test Cases</span>
            <strong>{testCaseSummary.unmapped_test_cases ?? 0}</strong>
          </div>
        </div>

        <div className="rtm-table-wrapper">
          <table>
            <thead>
              <tr>
                <th>Test Case ID</th>
                <th>Title</th>
                <th>Scenario Type</th>
                <th>Steps</th>
                <th>Expected Result</th>
              </tr>
            </thead>

            <tbody>
              {testCases.length > 0 ? (
                testCases.map((item) => (
                  <tr key={getTestCaseId(item)}>
                    <td>{item.test_case_key}</td>
                    <td>{item.title}</td>
                    <td>
                      <span className="rtm-scenario-type">
                        {getScenarioLabel(item.scenario_type)}
                      </span>
                    </td>
                    <td>{item.steps || "—"}</td>
                    <td>{item.expected_result || "—"}</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan="5">No test cases found.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Requirement-Test Case Mapping */}
      <div className="rtm-card">
        <div className="rtm-ac-header">
          <div>
            <h3>Requirement–Test Case Mapping</h3>
            <p>
              Link test cases to requirements and optionally to
              acceptance criteria.
            </p>
          </div>
        </div>

        <form
          className="rtm-form-grid rtm-mapping-form"
          onSubmit={handleAddMapping}
        >
          <div>
            <label>Requirement</label>
            <select
              value={mappingRequirementId}
              onChange={(e) => {
                setMappingRequirementId(e.target.value);
                setMappingAcceptanceCriteriaId("");
                setMappingMessage("");
              }}
              required
            >
              <option value="">Select Requirement</option>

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

          <div>
            <label>Acceptance Criteria (Optional)</label>
            <select
              value={mappingAcceptanceCriteriaId}
              onChange={(e) =>
                setMappingAcceptanceCriteriaId(e.target.value)
              }
              disabled={!mappingRequirementId}
            >
              <option value="">No specific criterion</option>

              {mappingAcceptanceCriteria.map((item) => (
                <option
                  key={item.id ?? item.acceptance_criteria_id}
                  value={item.id ?? item.acceptance_criteria_id}
                >
                  {item.criterion_key} - {item.description}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label>Test Case</label>
            <select
              value={mappingTestCaseId}
              onChange={(e) => setMappingTestCaseId(e.target.value)}
              required
            >
              <option value="">Select Test Case</option>

              {testCases.map((item) => (
                <option
                  key={getTestCaseId(item)}
                  value={getTestCaseId(item)}
                >
                  {item.test_case_key} - {item.title}
                </option>
              ))}
            </select>
          </div>

          <div className="rtm-full-width rtm-form-actions">
            <button
              type="submit"
              className="rtm-primary-btn"
              disabled={
                savingMapping ||
                requirements.length === 0 ||
                testCases.length === 0
              }
            >
              {savingMapping ? "Saving Mapping..." : "Save Mapping"}
            </button>
          </div>
        </form>

        {mappingMessage && (
          <p className="rtm-message">{mappingMessage}</p>
        )}

        <div className="rtm-mapping-list">
          <div className="rtm-ac-header">
            <div>
              <h4>Existing Mappings</h4>
              <p>Total mappings: {mappings.length}</p>
            </div>

            <button
              type="button"
              className="rtm-secondary-btn"
              onClick={loadMappings}
            >
              Refresh Mappings
            </button>
          </div>

          <div className="rtm-table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Requirement</th>
                  <th>Acceptance Criteria</th>
                  <th>Test Case ID</th>
                  <th>Test Case Title</th>
                  <th>Scenario Type</th>
                  <th>Created At</th>
                </tr>
              </thead>

              <tbody>
                {mappings.length > 0 ? (
                  mappings.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <strong>{item.requirement_key}</strong>
                        <br />
                        {item.requirement_title}
                      </td>

                      <td>
                        {item.criterion_key || "Not specified"}
                      </td>

                      <td>{item.test_case_key}</td>

                      <td>{item.test_case_title}</td>

                      <td>
                        <span className="rtm-scenario-type">
                          {getScenarioLabel(item.scenario_type)}
                        </span>
                      </td>

                      <td>{item.created_at || "—"}</td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan="6">
                      No mappings found. Create your first mapping above.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

    </section>
  );
}

export default RequirementTraceability;
