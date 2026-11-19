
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
  const [gapAnalysis, setGapAnalysis] = useState(null);
  const [gapAnalysisLoading, setGapAnalysisLoading] = useState(false);
  const [gapAnalysisError, setGapAnalysisError] = useState("");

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
  const [selectedReviewMappingId, setSelectedReviewMappingId] = useState(null);
  const [mappingReviewHistory, setMappingReviewHistory] = useState([]);
  const [reviewDecision, setReviewDecision] = useState("confirmed");
  const [reviewerName, setReviewerName] = useState("");
  const [reviewerComments, setReviewerComments] = useState("");
  const [loadingReviewHistory, setLoadingReviewHistory] = useState(false);
  const [savingReview, setSavingReview] = useState(false);
  const [reviewMessage, setReviewMessage] = useState("");
  const [reviewError, setReviewError] = useState("");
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

    // Load RTM Gap Analysis
  const loadGapAnalysis = useCallback(async () => {
    setGapAnalysisLoading(true);
    setGapAnalysisError("");

    try {
      const response = await fetch(
        `${API_URL}/api/rtm/gap-analysis?project=${encodeURIComponent(PROJECT)}`
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Unable to load RTM gap analysis.")
        );
      }
      console.log("GAP ANALYSIS LIMITATIONS:", data.limitations);
      console.log("GAP ANALYSIS DATA:", data);
      setGapAnalysis(data);
    } catch (error) {
      setGapAnalysisError(
        error.message || "Unable to load RTM gap analysis."
      );
    } finally {
      setGapAnalysisLoading(false);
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
    // Load review history for a selected RTM mapping
  const loadMappingReviewHistory = useCallback(async (mappingId) => {
    if (!mappingId) {
      setMappingReviewHistory([]);
      return;
    }

    setLoadingReviewHistory(true);
    setReviewError("");
    setReviewMessage("");

    try {
      const response = await fetch(
        `${API_URL}/api/rtm-mapping-reviews/${mappingId}`
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Unable to load review history.")
        );
      }

      setMappingReviewHistory(data.reviews || []);
      setSelectedReviewMappingId(mappingId);
    } catch (error) {
      setReviewError(error.message);
      setMappingReviewHistory([]);
    } finally {
      setLoadingReviewHistory(false);
    }
  }, []);


  

  // Submit a new RTM mapping review
  const handleSubmitMappingReview = async (event) => {
    event.preventDefault();

    if (!selectedReviewMappingId) {
      setReviewError("Please select an RTM mapping first.");
      return;
    }

    if (!reviewerName.trim()) {
      setReviewError("Reviewer name is required.");
      return;
    }

    setSavingReview(true);
    setReviewError("");
    setReviewMessage("");

    try {
      const response = await fetch(
        `${API_URL}/api/rtm-mapping-reviews/${selectedReviewMappingId}`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            decision: reviewDecision,
            reviewed_by: reviewerName.trim(),
            reviewer_comments: reviewerComments.trim() || null,
          }),
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          getErrorMessage(data, "Unable to save RTM mapping review.")
        );
      }

      setReviewMessage("RTM mapping review saved successfully.");
      setReviewerComments("");

      await loadMappingReviewHistory(selectedReviewMappingId);
    } catch (error) {
      setReviewError(error.message);
    } finally {
      setSavingReview(false);
    }
  };
  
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
  // Initial loading
  useEffect(() => {
  loadRTMData();
  loadMappings();
  loadGapAnalysis();
  }, [loadRTMData, loadMappings, loadGapAnalysis]);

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
  const mappingIntegrity = coverage?.mapping_integrity || {};

  const coverageRequirements = Array.isArray(coverage?.requirements)
    ? coverage.requirements
    : [];
  
  const gapSummary = gapAnalysis?.summary || {};

  const requirementGaps = Array.isArray(gapAnalysis?.requirement_gaps)
    ? gapAnalysis.requirement_gaps
    : [];

  const acceptanceCriteriaGaps = Array.isArray(gapAnalysis?.acceptance_criteria_gaps)
    ? gapAnalysis.acceptance_criteria_gaps
    : [];

  const scenarioGaps = Array.isArray(gapAnalysis?.scenario_gaps)
    ? gapAnalysis.scenario_gaps
    : [];

  const suspiciousMappings = Array.isArray(gapAnalysis?.suspicious_mappings)
    ? gapAnalysis.suspicious_mappings
    : [];

  const duplicateMappings = Array.isArray(gapAnalysis?.duplicate_mappings)
    ? gapAnalysis.duplicate_mappings
    : [];

  const invalidMappings = Array.isArray(gapAnalysis?.invalid_mappings)
    ? gapAnalysis.invalid_mappings
    : [];

  const recommendations = Array.isArray(gapAnalysis?.recommendations)
    ? gapAnalysis.recommendations
    : [];

  const limitations = Array.isArray(gapAnalysis?.limitations)
    ? gapAnalysis.limitations
    : [];
  const getRequirementLabel = (requirementId) => {
  const requirement = requirements.find(
    (item) =>
      String(getRequirementId(item)) === String(requirementId)
  );

  return requirement?.requirement_key || `ID ${requirementId}`;
  };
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
        return labels[scenario] || scenario;
  };
    
  const renderGapReport = () => (
    <section className="rtm-gap-report">
      <div className="rtm-gap-header">
        <div>
          <h3>RTM Gap Analysis Report</h3>
          <p>
            Review requirement traceability, acceptance criteria,
            scenario recommendations and mapping integrity.
          </p>
        </div>

        <span className="rtm-analysis-method">
          {gapAnalysis?.analysis_method || "Rule based"}
        </span>
      </div>

      {gapAnalysisLoading && (
        <p className="rtm-gap-info">Loading gap analysis...</p>
      )}

      {gapAnalysisError && (
        <div className="rtm-error">
          {gapAnalysisError}
          <button type="button" onClick={loadGapAnalysis}>
            Retry
          </button>
        </div>
      )}

      {!gapAnalysisLoading && !gapAnalysisError && gapAnalysis && (
        <>
          <div className="rtm-gap-summary-grid">
            <div className="rtm-gap-card">
              <span>Traceability</span>
              <strong>
                {gapSummary.traceability_percentage ?? 0}%
              </strong>
            </div>

            <div className="rtm-gap-card">
              <span>Acceptance Criteria Coverage</span>
              <strong>
                {gapSummary.acceptance_criteria_coverage_percentage ?? 0}%
              </strong>
            </div>

            <div className="rtm-gap-card">
              <span>Requirement Gaps</span>
              <strong>{requirementGaps.length}</strong>
            </div>

            <div className="rtm-gap-card">
              <span>Acceptance Criteria Gaps</span>
              <strong>{acceptanceCriteriaGaps.length}</strong>
            </div>

            <div className="rtm-gap-card">
              <span>Scenario Recommendations</span>
              <strong>{scenarioGaps.length}</strong>
            </div>

            <div className="rtm-gap-card">
              <span>Suspicious Mappings</span>
              <strong>{suspiciousMappings.length}</strong>
            </div>

            <div className="rtm-gap-card">
              <span>Invalid Mappings</span>
              <strong>{invalidMappings.length}</strong>
            </div>

            <div className="rtm-gap-card">
              <span>Duplicate Mappings</span>
              <strong>{duplicateMappings.length}</strong>
            </div>
          </div>

          {/* Requirement Gaps */}
          <div className="rtm-gap-panel">
            <h4>Requirement Coverage Gaps</h4>

            {requirementGaps.length === 0 ? (
              <p className="rtm-gap-empty">
                No requirement coverage gaps detected.
              </p>
            ) : (
              <div className="rtm-gap-list">
                {requirementGaps.map((item, index) => (
                  <div
                    className="rtm-gap-item"
                    key={`${item.requirement_id}-${index}`}
                  >
                    <strong>{item.requirement_title}</strong>
                    <span>
                      Requirement: {getRequirementLabel(item.requirement_id)}
                    </span>
                    <span>
                      Status: {getStatusLabel(item.coverage_status)}
                    </span>
                    <span>
                      Acceptance Criteria:
                      {" "}{item.covered_acceptance_criteria ?? 0}
                      {" / "}{item.total_acceptance_criteria ?? 0}
                    </span>
                    <span>
                      Uncovered Criteria:
                      {" "}{item.uncovered_acceptance_criteria ?? 0}
                    </span>
                    <span>
                      Mapped Test Cases: {item.mapped_test_cases ?? 0}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Acceptance Criteria Gaps */}
          <div className="rtm-gap-panel">
            <h4>Acceptance Criteria Gaps</h4>

            {acceptanceCriteriaGaps.length === 0 ? (
              <p className="rtm-gap-empty">
                All acceptance criteria have valid mapped coverage.
              </p>
            ) : (
              <div className="rtm-gap-list">
                {acceptanceCriteriaGaps.map((item, index) => (
                  <div
                    className="rtm-gap-item"
                    key={`${item.acceptance_criteria_id}-${index}`}
                  >
                    <strong>
                      Acceptance Criteria #{item.acceptance_criteria_id}
                    </strong>
                    <span>
                      Requirement: {getRequirementLabel(item.requirement_id)}
                    </span>
                    <p>{item.description || "No description available."}</p>
                    <span>
                      Status: {getStatusLabel(item.coverage_status)}
                    </span>
                    <p>{item.recommended_action}</p>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Scenario Gaps */}
          <div className="rtm-gap-panel">
            <h4>Recommended Scenario Coverage</h4>
            <p className="rtm-gap-description">
              These are suggested test scenarios, not confirmed defects.
            </p>

            {scenarioGaps.length === 0 ? (
              <p className="rtm-gap-empty">
                No recommended scenario gaps detected.
              </p>
            ) : (
              <div className="rtm-gap-list">
                {scenarioGaps.map((item, index) => (
                  <div
                    className="rtm-gap-item"
                    key={`${item.requirement_id}-${index}`}
                  >
                    <strong>{item.requirement_title}</strong>
                   <span>
                      Requirement: {getRequirementLabel(item.requirement_id)}
                    </span>

                    <div><span>
                      Requirement: {getRequirementLabel(item.requirement_id)}
                    </span>
                      <b>Existing scenarios: </b>
                      {(item.existing_scenarios || [])
                        .map(getScenarioLabel)
                        .join(", ") || "None"}
                    </div>

                    <div>
                      <b>Recommended scenarios: </b>
                      {(item.missing_scenarios || [])
                        .map(getScenarioLabel)
                        .join(", ") || "None"}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Suspicious Mappings */}
          <div className="rtm-gap-panel">
            <h4>Suspicious Mappings — Manual Review</h4>
            <p className="rtm-gap-description">
              Low keyword overlap is a review signal only. It does not
              automatically mean that a mapping is incorrect.
            </p>

            {suspiciousMappings.length === 0 ? (
              <p className="rtm-gap-empty">
                No suspicious mappings detected.
              </p>
            ) : (
              <div className="rtm-gap-list">
                {suspiciousMappings.map((item, index) => (
                  <div
                    className="rtm-gap-item"
                    key={`${item.requirement_id}-${item.test_case_id}-${index}`}
                  >
                    <strong>{item.requirement_title}</strong>
                    <span>Requirement ID: {item.requirement_id}</span>
                    <span>
                      Acceptance Criteria ID: {item.acceptance_criteria_id}
                    </span>
                    <span>Test Case ID: {item.test_case_id}</span>
                    <span>
                      Test Case: {item.test_case_title || "Not available"}
                    </span>
                    <span>
                      Keyword Overlap: {item.overlap_percentage ?? 0}%
                    </span>
                    <span>
                      Common Keywords:{" "}
                      {(item.common_keywords || []).join(", ") || "None"}
                    </span>
                    <p>{item.reason}</p>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Invalid Mappings */}
          <div className="rtm-gap-panel">
            <h4>Invalid Mappings</h4>

            {invalidMappings.length === 0 ? (
              <p className="rtm-gap-empty">
                No invalid mappings detected.
              </p>
            ) : (
              <div className="rtm-gap-list">
                {invalidMappings.map((item, index) => (
                  <div
                    className="rtm-gap-item"
                    key={`${item.mapping_id}-${index}`}
                  >
                    <strong>Mapping ID: {item.mapping_id}</strong>
                    <span>Requirement ID: {item.requirement_id}</span>
                    <span>
                      Acceptance Criteria ID: {item.acceptance_criteria_id}
                    </span>
                    <span>Test Case ID: {item.test_case_id}</span>
                    <p>
                      Errors: {(item.errors || []).join("; ")}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Duplicate Mappings */}
          <div className="rtm-gap-panel">
            <h4>Duplicate Mappings</h4>

            {duplicateMappings.length === 0 ? (
              <p className="rtm-gap-empty">
                No duplicate mappings detected.
              </p>
            ) : (
              <div className="rtm-gap-list">
                {duplicateMappings.map((item, index) => (
                  <div
                    className="rtm-gap-item"
                    key={`${item.mapping_id}-${index}`}
                  >
                    <strong>Mapping ID: {item.mapping_id}</strong>
                    <span>Requirement ID: {item.requirement_id}</span>
                    <span>
                      Acceptance Criteria ID: {item.acceptance_criteria_id}
                    </span>
                    <span>Test Case ID: {item.test_case_id}</span>
                    <span>Status: {item.status}</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Recommendations */}
          <div className="rtm-gap-panel">
            <h4>QA Recommendations</h4>

            {recommendations.map((item, index) => (
              <div
                className="rtm-gap-recommendation"
                key={`${item.category}-${index}`}
              >
                <strong>
                  {item.priority?.toUpperCase()} — {item.category}
                </strong>
                <p>{item.message}</p>
                <span>{item.action}</span>
              </div>
            ))}
          </div>

          {/* Limitations */}
          <details className="rtm-gap-limitations">
            <summary>Analysis Method and Limitations</summary>
            {limitations.length > 0 ? (
              <ul>
                {limitations.map((item, index) => {
                  const message =
                    typeof item === "string"
                      ? item
                      : item?.message || item?.description || "";

                  return message.trim() ? (
                    <li key={index}>{message}</li>
                  ) : null;
                })}
              </ul>
            ) : (
              <p>No analysis limitations were returned.</p>
            )}
          </details>
        </>
      )}
    </section>
  );

   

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
              loadGapAnalysis();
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
        <div className="rtm-summary-card">
          <span>Test Case Coverage</span>
          <strong>{testCaseSummary.coverage_percentage ?? 0}%</strong>
        </div>

        <div className="rtm-summary-card">
          <span>Invalid Mappings</span>
          <strong>{mappingIntegrity.invalid_mapping_count ?? 0}</strong>
        </div>

        <div className="rtm-summary-card">
          <span>Duplicate Mapping Groups</span>
          <strong>{mappingIntegrity.duplicate_mapping_groups ?? 0}</strong>
        </div>

        <div className="rtm-summary-card">
          <span>Duplicate Extra Rows</span>
          <strong>{mappingIntegrity.duplicate_mapping_count ?? 0}</strong>
        </div>
      </div>

      <p className="rtm-coverage-note">
        Coverage formula: Fully covered requirements / Total requirements ×
        100. Partially covered requirements are not counted as fully covered.
      </p>
      {renderGapReport()}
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
                  <th>Actions</th>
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
                      <td>
                        <button
                          type="button"
                          className="rtm-secondary-btn"
                          onClick={() => {
                            setSelectedReviewMappingId(item.id);
                            setReviewDecision("confirmed");
                            setReviewMessage("");
                            setReviewError("");
                            loadMappingReviewHistory(item.id);
                          }}
                          disabled={loadingReviewHistory}
                        >
                          Review
                        </button>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan="7">
                      No mappings found. Create your first mapping above.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
                  {/* RTM Mapping Review Panel */}
          {selectedReviewMappingId && (
            <div className="rtm-review-panel">
              <div className="rtm-ac-header">
                <div>
                  <h4>RTM Mapping Review</h4>
                  <p>
                    Mapping ID: {selectedReviewMappingId}
                  </p>
                </div>

                <button
                  type="button"
                  className="rtm-secondary-btn"
                  onClick={() => {
                    setSelectedReviewMappingId(null);
                    setMappingReviewHistory([]);
                    setReviewError("");
                    setReviewMessage("");
                  }}
                >
                  Close
                </button>
              </div>

              {(() => {
                const selectedMapping = mappings.find(
                  (item) => item.id === selectedReviewMappingId
                );

                return selectedMapping ? (
                  <div className="rtm-review-mapping-info">
                    <p>
                      <strong>Requirement:</strong>{" "}
                      {selectedMapping.requirement_key} —{" "}
                      {selectedMapping.requirement_title}
                    </p>
                    <p>
                      <strong>Test Case:</strong>{" "}
                      {selectedMapping.test_case_key} —{" "}
                      {selectedMapping.test_case_title}
                    </p>
                  </div>
                ) : null;
              })()}

              <form
                className="rtm-review-form"
                onSubmit={handleSubmitMappingReview}
              >
                <h4>Submit Review</h4>

                <label>Reviewer Name *</label>
                <input
                  type="text"
                  value={reviewerName}
                  onChange={(event) =>
                    setReviewerName(event.target.value)
                  }
                  placeholder="Enter reviewer name"
                  required
                />

                <label>Review Decision *</label>
                <select
                  value={reviewDecision}
                  onChange={(event) =>
                    setReviewDecision(event.target.value)
                  }
                >
                  <option value="confirmed">Confirmed</option>
                  <option value="needs_correction">
                    Needs Correction
                  </option>
                </select>

                <label>Reviewer Comments</label>
                <textarea
                  value={reviewerComments}
                  onChange={(event) =>
                    setReviewerComments(event.target.value)
                  }
                  placeholder="Enter review comments (optional)"
                  rows="3"
                />

                {reviewError && (
                  <p className="rtm-error">{reviewError}</p>
                )}

                {reviewMessage && (
                  <p className="rtm-message">{reviewMessage}</p>
                )}

                <button
                  type="submit"
                  className="rtm-primary-btn"
                  disabled={savingReview || loadingReviewHistory}
                >
                  {savingReview ? "Saving Review..." : "Submit Review"}
                </button>
              </form>

              <div className="rtm-review-history">
                <h4>Review History</h4>

                {!loadingReviewHistory && mappingReviewHistory.length > 0 && (
                  <div className="rtm-review-summary">
                    <div className="rtm-review-summary-card">
                      <span>Total Reviews</span>
                      <strong>{mappingReviewHistory.length}</strong>
                    </div>

                    <div className="rtm-review-summary-card">
                      <span>Confirmed</span>
                      <strong>
                        {mappingReviewHistory.filter(
                          (review) => review.decision === "confirmed"
                        ).length}
                      </strong>
                    </div>

                    <div className="rtm-review-summary-card">
                      <span>Needs Correction</span>
                      <strong>
                        {mappingReviewHistory.filter(
                          (review) => review.decision === "needs_correction"
                        ).length}
                      </strong>
                    </div>
                  </div>
                )}

                {loadingReviewHistory ? (
                  <p>Loading review history...</p>
                ) : mappingReviewHistory.length === 0 ? (
                  <p className="rtm-gap-empty">
                    No review history available for this mapping.
                  </p>
                ) : (
                  
                mappingReviewHistory.map((review) => {
                  const isConfirmed = review.decision === "confirmed";

                  return (
                    <div
                      className={`rtm-review-item ${
                        isConfirmed ? "confirmed" : "needs-correction"
                      }`}
                      key={review.review_id}
                    >
                      <span
                        className={`rtm-review-badge ${
                          isConfirmed ? "confirmed" : "needs-correction"
                        }`}
                      >
                        {isConfirmed ? "Confirmed" : "Needs Correction"}
                      </span>

                      <p>
                        <strong>Reviewer:</strong>{" "}
                        {review.reviewed_by}
                      </p>

                      <p>
                        <strong>Comments:</strong>{" "}
                        {review.reviewer_comments || "No comments provided."}
                      </p>

                      <div className="rtm-review-meta">
                        <span>
                          Reviewed At: {review.reviewed_at}
                        </span>
                      </div>
                    </div>
                  );
                })

                )}
              </div>
            </div>
            )}
      </div>

    </section>
  );
}

export default RequirementTraceability;
