import React, {
  useCallback,
  useEffect,
  useMemo,
  useState
} from "react";

import "./App.css";
import TestDataIntelligence from "./components/TestDataIntelligence";
import TestDataGenerator from "./components/TestDataGenerator";
import RequirementTraceability from "./components/RequirementTraceability";
import RequirementReview from "./components/RequirementReview";
import ProjectRegistry from "./components/ProjectRegistry";
import ProjectUnderstanding from "./components/ProjectUnderstanding";
import GuidedAnalysisWorkspace from "./components/GuidedAnalysisWorkspace";
import PlaywrightReportUpload from "./components/PlaywrightReportUpload";
import RequirementImportHistory from "./components/RequirementImportHistory";
import RequirementDocumentUpload from "./components/RequirementDocumentUpload";
import APIAutomation from "./components/APIAutomation";

const API_URL = "http://127.0.0.1:8000";

const NAVIGATION = [
  {
    id: "dashboard",
    title: "Dashboard",
    items: [
      { id: "overview", title: "Overview" }
    ]
  },
    {
    id: "project-management",
    title: "Project Management",
    items: [
      { id: "project-registry", title: "Project Registry" },
      { id: "project-understanding", title: "Project Understanding" }
    ]
  },
  {
    id: "guided-analysis",
    title: "Guided Analysis",
    items: [
      { id: "analysis-workspace", title: "Analysis Workspace" }
    ]
  },
  {
  id: "test-management",
  title: "Test Management",
  items: [
    { id: "requirement-document-upload", title: "Requirement Document Upload" },
    { id: "requirement-traceability", title: "Requirement Traceability" },
    { id: "requirement-review", title: "Requirement Review & Approval" },
    { id: "requirement-import-history", title: "RTM Import History" }
  ]
  },
  {
    id: "test-data",
    title: "Test Data",
    items: [
      { id: "test-data-intelligence", title: "Test Data Intelligence" },
      { id: "test-data-generator", title: "Test Data Generator" }
    ]
  },
  {
  id: "execution",
  title: "Execution",
  items: [
    { id: "api-automation", title: "API Automation" },
    { id: "import-playwright-report", title: "Import Playwright Report" },
    { id: "recent-runs", title: "Recent Test Runs" },
    { id: "test-details", title: "Test Details" }
    
  ]
  },
  {
    id: "failure-intelligence",
    title: "Failure Intelligence",
    items: [
      { id: "duplicate-detection", title: "Duplicate Detection" },
      { id: "failure-analytics", title: "Failure Analytics" }
    ]
  },
  {
    id: "flaky-intelligence",
    title: "Flaky Test Intelligence",
    items: [
      { id: "flaky-tests", title: "Flaky Tests" },
      { id: "flaky-trends", title: "Flaky Test Trends" }
    ]
  },
  {
    id: "root-cause",
    title: "Root Cause Intelligence",
    items: [
      { id: "root-cause-correlation", title: "Root Cause Correlation" },
      { id: "root-cause-analysis", title: "Root Cause Analysis" }
    ]
  }
];

function cleanErrorText(value) {
  if (!value) return "";
  return String(value).replace(/\u001b\[[0-9;]*m/g, "");
}

function getRunsFromResponse(data) {
  if (Array.isArray(data)) return data;

  return (
    data?.runs ??
    data?.test_runs ??
    data?.items ??
    data?.data ??
    []
  );
}

function getNumber(...values) {
  for (const value of values) {
    if (value !== undefined && value !== null && value !== "") {
      const number = Number(value);
      if (Number.isFinite(number)) return number;
    }
  }
  return 0;
}
// Centralized execution status normalization
function normalizeExecutionCounts(run) {
  const totalTests = getNumber(
    run.total_tests,
    run.total
  );

  const error = getNumber(run.error, run.error_tests);
  const timedOut = getNumber(run.timed_out, run.timed_out_tests);

  const combinedFailed = getNumber(
    run.failed_total,
    run.failed,
    run.failed_tests
  );

  const failed =
    run.failed_only !== undefined && run.failed_only !== null
      ? getNumber(run.failed_only)
      : Math.max(0, combinedFailed - error - timedOut);

  const counts = {
    totalTests,
    passed: getNumber(run.passed, run.passed_tests),
    failed,
    error,
    timedOut,
    skipped: getNumber(run.skipped, run.skipped_tests),
    flaky: getNumber(run.flaky, run.flaky_tests),
    unknown: getNumber(run.unknown, run.unknown_tests)
  };

  const statusTotal =
    counts.passed +
    counts.failed +
    counts.error +
    counts.timedOut +
    counts.skipped +
    counts.flaky +
    counts.unknown;

  return {
    ...counts,
    statusTotal,
    difference: totalTests - statusTotal,
    isReconciled: totalTests === statusTotal
  };
}

function getRunId(run) {
  return run.run_id ?? run.id ?? "";
}

function getProject(run) {
  return run.project ?? run.project_name ?? "N/A";
}

function getFramework(run) {
  return String(run.framework ?? "unknown").toLowerCase();
}


function formatFramework(framework) {
  const normalized = String(framework ?? "unknown")
    .trim()
    .toLowerCase();

  const labels = {
    playwright: "Playwright",
    selenium: "Selenium",
    api: "API",
    unknown: "Unknown"
  };

  return labels[normalized] || normalized.toUpperCase();
}


function isFailureStatus(status) {
  return [
    "failed",
    "error",
    "timed_out",
    "flaky"
  ].includes(String(status ?? "").toLowerCase());
}

function matchesStatus(test, selectedStatus) {
  const status = String(test.status ?? "unknown").toLowerCase();

  if (selectedStatus === "all") return true;

  if (selectedStatus === "failed") {
    return ["failed", "error", "timed_out"].includes(status);
  }

  return status === selectedStatus;
}

// Local fallback failure analysis
function analyzeFailure(test) {
  const error = cleanErrorText(test.error_message || "");
  const stack = cleanErrorText(test.stack_trace || "");
  const fullError = `${error}\n${stack}`;
  const normalizedError = fullError.toLowerCase();

  const category = String(
    test.failure_category || ""
  ).toLowerCase();

  
  const expectedLabelMatch = fullError.match(
    /\bExpected:\s*([^\r\n]+)/i
  );

  const receivedLabelMatch = fullError.match(
    /\bReceived:\s*([^\r\n]+)/i
  );

  // Supports: Expected dashboard heading but received login error
  const inlineExpectedMatch = fullError.match(
    /\bExpected\s+(.+?)\s+but\s+(?:received|got)\s+(.+?)(?:[.!]?\s*$)/im
  );

  const expectedValue = expectedLabelMatch
    ? expectedLabelMatch[1].trim()
    : inlineExpectedMatch
      ? inlineExpectedMatch[1].trim()
      : "Not available";

  const actualValue = receivedLabelMatch
    ? receivedLabelMatch[1].trim()
    : inlineExpectedMatch
      ? inlineExpectedMatch[2].trim()
      : "Not available";


  const locationMatch = fullError.match(
    /at\s+(.+?):(\d+):(\d+)/m
  );

  const sourceLocation = locationMatch
    ? locationMatch[1].trim()
    : "Not available";

  const lineNumber = locationMatch
    ? locationMatch[2]
    : "Not available";

  const columnNumber = locationMatch
    ? locationMatch[3]
    : "Not available";

  if (
    category.includes("assertion") ||
    normalizedError.includes("expected:") ||
    normalizedError.includes("to be(expected)")
  ) {
    return {
      type: "Assertion Failure",
      severity: "Medium",
      expectedValue,
      actualValue,
      sourceLocation,
      lineNumber,
      columnNumber,
      rootCause:
        "The actual result does not match the expected result.",
      possibleReason:
        "Incorrect test data, incorrect expected value, or an application logic issue.",
      recommendation:
        "Verify the expected value, actual application response, and test data."
    };
  }

  if (
    normalizedError.includes("timeout") ||
    category.includes("timeout")
  ) {
    return {
      type: "Timeout Failure",
      severity: "High",
      expectedValue,
      actualValue,
      sourceLocation,
      lineNumber,
      columnNumber,
      rootCause:
        "An expected operation did not complete within the allowed time.",
      possibleReason:
        "Slow application response, delayed element loading, or insufficient timeout.",
      recommendation:
        "Check application performance, wait conditions, and network response."
    };
  }

  if (
    normalizedError.includes("locator") ||
    normalizedError.includes("not found") ||
    normalizedError.includes("strict mode") ||
    normalizedError.includes("element not found") ||
    normalizedError.includes("nosuchelement")
  ) {
    return {
      type: "Locator Failure",
      severity: "Medium",
      expectedValue,
      actualValue,
      sourceLocation,
      lineNumber,
      columnNumber,
      rootCause:
        "The automation test could not identify the expected element.",
      possibleReason:
        "Incorrect locator, changed UI, or an element that is not visible.",
      recommendation:
        "Inspect the DOM and verify the locator, visibility, and element state."
    };
  }

  if (
    normalizedError.includes("network") ||
    normalizedError.includes("connection refused") ||
    normalizedError.includes("http")
  ) {
    return {
      type: "Network / API Failure",
      severity: "High",
      expectedValue,
      actualValue,
      sourceLocation,
      lineNumber,
      columnNumber,
      rootCause:
        "The test encountered a network or API communication problem.",
      possibleReason:
        "Service unavailable, incorrect endpoint, or unexpected API response.",
      recommendation:
        "Verify the API endpoint, service availability, response status, and logs."
    };
  }

  if (
    normalizedError.includes("nullpointer") ||
    normalizedError.includes("cannot read properties") ||
    normalizedError.includes("undefined")
  ) {
    return {
      type: "Application / Data Error",
      severity: "High",
      expectedValue,
      actualValue,
      sourceLocation,
      lineNumber,
      columnNumber,
      rootCause:
        "The test encountered a null or undefined value.",
      possibleReason:
        "Missing test data, an uninitialized variable, or an unexpected application response.",
      recommendation:
        "Check test data, object initialization, and application response."
    };
  }

  return {
    type: test.failure_category || "Unknown Failure",
    severity: "Medium",
    expectedValue,
    actualValue,
    sourceLocation,
    lineNumber,
    columnNumber,
    rootCause:
      "The test execution failed. The exact root cause needs investigation.",
    possibleReason:
      "Application issue, test script issue, environment problem, or test data issue.",
    recommendation:
      "Review the error message and stack trace to identify the failing operation."
  };
}


// Merge backend analysis with local fallback analysis
function buildFailureAnalysis(test, backendAnalysis) {
  const localAnalysis = analyzeFailure(test);

  const backend =
    test.failure_analysis ||
    backendAnalysis ||
    {};

  return {
    ...localAnalysis,
    ...backend,

    // Intelligence classification from backend
    type:
      backend.failure_category ||
      localAnalysis.type ||
      "Unknown Failure",

    // Original category from execution report
    reportedCategory:
      test.failure_category || "Not reported",

    severity:
      backend.severity ||
      localAnalysis.severity ||
      "Medium",

    rootCause:
      backend.root_cause ||
      localAnalysis.rootCause ||
      "Not available",

    possibleReason:
      backend.probable_cause ||
      localAnalysis.possibleReason ||
      "Not available",

    recommendation:
      backend.qa_recommendation ||
      backend.recommendation ||
      localAnalysis.recommendation ||
      "Not available",

    // Preserve evidence extracted by the local analyzer.
    // Use backend values only when they are actually provided.
    expectedValue:
      backend.expected_value ??
      localAnalysis.expectedValue ??
      "Not available",

    actualValue:
      backend.actual_value ??
      localAnalysis.actualValue ??
      "Not available",

    sourceLocation:
      test.source_file ??
      backend.source_file ??
      backend.source_location ??
      localAnalysis.sourceLocation ??
      "Not available",

    lineNumber:
      test.line_number ??
      backend.line_number ??
      localAnalysis.lineNumber ??
      "Not available",

    columnNumber:
      test.column_number ??
      backend.column_number ??
      localAnalysis.columnNumber ??
      "Not available",

    debuggingSteps: Array.isArray(backend.debugging_steps)
      ? backend.debugging_steps
      : Array.isArray(localAnalysis.debuggingSteps)
      ? localAnalysis.debuggingSteps
      : [],

    frameworkInsight:
     backend.framework_insight || localAnalysis.frameworkInsight || "Not available",

    confidence: backend.confidence ?? null,

    analysisType:
      backend.analysis_type || "Local rule-based"
  };
}

function App() {
  const [runs, setRuns] = useState([]);
  const [summary, setSummary] = useState({});

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [selectedRun, setSelectedRun] = useState(null);
  const [testDetails, setTestDetails] = useState([]);
  const [runAnalyses, setRunAnalyses] = useState([]);

  const [detailsLoading, setDetailsLoading] = useState(false);
  const [detailsError, setDetailsError] = useState("");

  const [frameworkFilter, setFrameworkFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [runSearch, setRunSearch] = useState("");
  const [sortBy, setSortBy] = useState("newest");
  const [pageSize, setPageSize] = useState(10);
  const [currentPage, setCurrentPage] = useState(1);

  const [expandedFailure, setExpandedFailure] = useState(null);

  // Failure detection
  const [failureGroups, setFailureGroups] = useState([]);
  const [incompleteFailures, setIncompleteFailures] = useState([]);

  const [failureDetectionLoading, setFailureDetectionLoading] =
    useState(true);

  const [failureDetectionError, setFailureDetectionError] =
    useState("");

  // Failure analytics
  const [analyticsProjectFilter, setAnalyticsProjectFilter] =
    useState("all");

  const [analyticsFrameworkFilter, setAnalyticsFrameworkFilter] =
    useState("all");

  const [analyticsStartDate, setAnalyticsStartDate] =
    useState("");

  const [analyticsEndDate, setAnalyticsEndDate] =
    useState("");

  const [appliedAnalyticsFilters, setAppliedAnalyticsFilters] =
    useState({});
  const [failureAnalytics, setFailureAnalytics] = useState(null);

  const [failureAnalyticsLoading, setFailureAnalyticsLoading] =
    useState(true);

  const [failureAnalyticsError, setFailureAnalyticsError] =
    useState("");

  // Flaky Test Intelligence
  const [flakyTests, setFlakyTests] = useState([]);
  const [flakySummary, setFlakySummary] = useState(null);
  const [flakyTestsLoading, setFlakyTestsLoading] = useState(true);
  const [flakyTestsError, setFlakyTestsError] = useState("");

  // Flaky Test Trend Analysis
  const [flakyTrends, setFlakyTrends] = useState([]);
  const [flakyTrendsLoading, setFlakyTrendsLoading] = useState(true);
  const [flakyTrendsError, setFlakyTrendsError] = useState("");

  // Root Cause Intelligence
const [rootCauseData, setRootCauseData] = useState(null);
const [rootCauseLoading, setRootCauseLoading] = useState(true);
const [rootCauseError, setRootCauseError] = useState("");
const [expandedRootCause, setExpandedRootCause] = useState(null);
// Flaky Test Root Cause Correlation
const [correlationData, setCorrelationData] = useState(null);
const [correlationLoading, setCorrelationLoading] = useState(true);
const [correlationError, setCorrelationError] = useState("");

 // Flaky Test Filters - Persistent State

const [flakyProjectFilter, setFlakyProjectFilter] = useState(() => {
  return localStorage.getItem("qa_flaky_project_filter") || "all";
});

const [flakyFrameworkFilter, setFlakyFrameworkFilter] = useState(() => {
  return localStorage.getItem("qa_flaky_framework_filter") || "all";
});

// Root Cause Intelligence Filters
const [rootCauseProjectFilter, setRootCauseProjectFilter] =
  useState("all");

const [rootCauseFrameworkFilter, setRootCauseFrameworkFilter] =
  useState("all");

// Dashboard refresh timestamp
const [lastUpdated, setLastUpdated] = useState(null);

// Sidebar Navigation
const [activeMenu, setActiveMenu] = useState("dashboard");
const [activeSubMenu, setActiveSubMenu] = useState("overview");
const [expandedMenu, setExpandedMenu] = useState("dashboard");
const [activeAnalysisProject, setActiveAnalysisProject] = useState(null);
const handleMenuClick = (menu) => {
  const isExpanded = expandedMenu === menu.id;

  if (isExpanded) {
    setExpandedMenu(null);
    return;
  }

  setExpandedMenu(menu.id);
  setActiveMenu(menu.id);

  // Select first submenu if current selection
  // does not belong to this parent menu.
  const submenuExists = menu.items.some(
    (item) => item.id === activeSubMenu
  );

  if (!submenuExists && menu.items.length > 0) {
    setActiveSubMenu(menu.items[0].id);
  }
};

const handleSubMenuClick = (menuId, itemId) => {
  setActiveMenu(menuId);
  setActiveSubMenu(itemId);
  setExpandedMenu(menuId);
};


// Persist flaky filters
useEffect(() => {
  localStorage.setItem(
    "qa_flaky_project_filter",
    flakyProjectFilter
  );
}, [flakyProjectFilter]);

useEffect(() => {
  setCurrentPage(1);
}, [frameworkFilter, statusFilter, runSearch, pageSize]);

useEffect(() => {
  localStorage.setItem(
    "qa_flaky_framework_filter",
    flakyFrameworkFilter
  );
}, [flakyFrameworkFilter]);

  // Load dashboard
  const loadDashboard = useCallback(async (showLoading = true) => {
    if (showLoading) {
          setLoading(true);
        }

        setError("");
    try {
      const [runsResponse, summaryResponse] = await Promise.all([
        fetch(`${API_URL}/api/test-runs`),
        fetch(`${API_URL}/api/summary`)
      ]);

      if (!runsResponse.ok) {
        throw new Error("Unable to load test runs from backend.");
      }

      const runsData = await runsResponse.json();
      const runsList = getRunsFromResponse(runsData);

      if (!Array.isArray(runsList)) {
        throw new Error("Unexpected test runs API response.");
      }

      setRuns(runsList);

      if (!summaryResponse.ok) {
        throw new Error("Unable to load dashboard summary.");
      }

     const summaryData = await summaryResponse.json();

      setSummary(summaryData);
      setLastUpdated(new Date());
    } catch (err) {
      setError(err.message || "Unable to connect to backend.");
    } finally {
    if (showLoading) {
          setLoading(false);
        }
      }
        }, []);

  // Load duplicate and incomplete failures
  const loadFailureDetection = useCallback(async () => {
    setFailureDetectionLoading(true);
    setFailureDetectionError("");

    try {
      const response = await fetch(
        `${API_URL}/api/failure-groups`
      );

      if (!response.ok) {
        throw new Error("Unable to load failure detection data.");
      }

      const data = await response.json();

      setFailureGroups(
        Array.isArray(data.duplicate_groups)
          ? data.duplicate_groups
          : []
      );

      setIncompleteFailures(
        Array.isArray(data.incomplete_failures)
          ? data.incomplete_failures
          : []
      );
    } catch (err) {
      setFailureDetectionError(
        err.message || "Unable to load failure detection data."
      );
    } finally {
      setFailureDetectionLoading(false);
    }
  }, []);

  // Load failure analytics with optional filters
const loadFailureAnalytics = useCallback(async (filters = {}) => {
  setFailureAnalyticsLoading(true);
  setFailureAnalyticsError("");

  try {
    const params = new URLSearchParams();

    if (filters.project && filters.project !== "all") {
      params.append("project", filters.project);
    }

    if (filters.framework && filters.framework !== "all") {
      params.append("framework", filters.framework);
    }

    if (filters.start_date) {
      params.append("start_date", filters.start_date);
    }

    if (filters.end_date) {
      params.append("end_date", filters.end_date);
    }

    const queryString = params.toString();

    const url = queryString
      ? `${API_URL}/api/failure-analytics?${queryString}`
      : `${API_URL}/api/failure-analytics`;

    const response = await fetch(url);

    if (!response.ok) {
      throw new Error("Unable to load failure analytics.");
    }

    const data = await response.json();
    setFailureAnalytics(data);
  } catch (err) {
    setFailureAnalyticsError(
      err.message || "Unable to load failure analytics."
    );
  } finally {
    setFailureAnalyticsLoading(false);
  }
}, []);

  // Apply failure analytics filters
  const applyAnalyticsFilters = () => {
    const filters = {
      project: analyticsProjectFilter,
      framework: analyticsFrameworkFilter,
      start_date: analyticsStartDate,
      end_date: analyticsEndDate
    };

    if (
      analyticsStartDate &&
      analyticsEndDate &&
      analyticsStartDate > analyticsEndDate
    ) {
      setFailureAnalyticsError(
        "Start date cannot be later than end date."
      );
      return;
    }

    setAppliedAnalyticsFilters(filters);
    loadFailureAnalytics(filters);
  };

  // Reset failure analytics filters
  const resetAnalyticsFilters = () => {
    setAnalyticsProjectFilter("all");
    setAnalyticsFrameworkFilter("all");
    setAnalyticsStartDate("");
    setAnalyticsEndDate("");

    setAppliedAnalyticsFilters({});
    loadFailureAnalytics({});
  };

  // Load flaky test intelligence
  const loadFlakyTests = useCallback(async () => {
    setFlakyTestsLoading(true);
    setFlakyTestsError("");

    try {
      const params = new URLSearchParams();

      if (flakyProjectFilter !== "all") {
        params.append("project", flakyProjectFilter);
      }

      if (flakyFrameworkFilter !== "all") {
        params.append("framework", flakyFrameworkFilter);
      }

      console.log("Flaky Filters:", {
        project: flakyProjectFilter,
        framework: flakyFrameworkFilter
      });
      const response = await fetch(
        `${API_URL}/api/flaky-tests?${params.toString()}`
      );

      if (!response.ok) {
        throw new Error("Unable to load flaky tests.");
      }

      const data = await response.json();
      console.log("Filtered Flaky API Response:", data);

      setFlakyTests(
        Array.isArray(data.flaky_tests)
          ? data.flaky_tests
          : []
      );

      setFlakySummary(data);
      console.log(
        "Updated Flaky Summary:",
        data.total_test_groups_analyzed
      );
    } catch (err) {
      setFlakyTestsError(
        err.message || "Unable to load flaky tests."
      );
    } finally {
      setFlakyTestsLoading(false);
    }
  }, [flakyProjectFilter, flakyFrameworkFilter]);

  // Load flaky test trend analysis
  const loadFlakyTrends = useCallback(async () => {
    setFlakyTrendsLoading(true);
    setFlakyTrendsError("");

    try {
      const params = new URLSearchParams();

      if (flakyProjectFilter !== "all") {
        params.append("project", flakyProjectFilter);
      }

      if (flakyFrameworkFilter !== "all") {
        params.append("framework", flakyFrameworkFilter);
      }

      const response = await fetch(
        `${API_URL}/api/flaky-test-trends?${params.toString()}`
      );

      if (!response.ok) {
        throw new Error("Unable to load flaky test trends.");
      }

      const data = await response.json();

      setFlakyTrends(
        Array.isArray(data.test_trends)
          ? data.test_trends
          : []
      );
    } catch (err) {
      setFlakyTrendsError(
        err.message || "Unable to load flaky test trends."
      );
    } finally {
      setFlakyTrendsLoading(false);
    }
  }, [flakyProjectFilter, flakyFrameworkFilter]);

  
  // Load Root Cause Intelligence
  const loadRootCauseIntelligence = useCallback(async () => {
    setRootCauseLoading(true);
    setRootCauseError("");

    try {
      const params = new URLSearchParams();

      if (rootCauseProjectFilter !== "all") {
        params.append("project", rootCauseProjectFilter);
      }

      if (rootCauseFrameworkFilter !== "all") {
        params.append("framework", rootCauseFrameworkFilter);
      }

      const response = await fetch(
        `${API_URL}/api/root-cause-intelligence?${params.toString()}`
      );

      if (!response.ok) {
        throw new Error("Unable to load root cause intelligence.");
      }

      const data = await response.json();

      setRootCauseData(data);

    } catch (err) {
      setRootCauseError(
        err.message || "Unable to load root cause intelligence."
      );
    } finally {
      setRootCauseLoading(false);
    }
  }, [rootCauseProjectFilter, rootCauseFrameworkFilter]);

  // Load Flaky Test Root Cause Correlation
const loadCorrelationData = useCallback(async () => {
  setCorrelationLoading(true);
  setCorrelationError("");

  try {
    const params = new URLSearchParams();

    if (rootCauseProjectFilter !== "all") {
      params.append("project", rootCauseProjectFilter);
    }

    if (rootCauseFrameworkFilter !== "all") {
      params.append("framework", rootCauseFrameworkFilter);
    }
    const response = await fetch(
      `${API_URL}/api/flaky-root-cause-correlation?${params.toString()}`
    );

    if (!response.ok) {
      throw new Error("Unable to load flaky root cause correlation.");
    }

    const data = await response.json();

    setCorrelationData(data);

  } catch (err) {
    setCorrelationError(
      err.message || "Unable to load correlation data."
    );
  } finally {
    setCorrelationLoading(false);
  }
  }, [rootCauseProjectFilter, rootCauseFrameworkFilter]);


  // Flaky filter options
  const flakyProjects = [
    ...new Set(runs.map((run) => getProject(run)).filter(Boolean))
  ];

  const flakyFrameworks = [
    ...new Set(runs.map((run) => getFramework(run)).filter(Boolean))
  ];

  // Initial loading
  useEffect(() => {
    loadDashboard();
    loadFailureDetection();
    loadFailureAnalytics();
    loadFlakyTests();
    loadFlakyTrends();
    loadRootCauseIntelligence();
    loadCorrelationData();
  }, [
    loadDashboard,
    loadFailureDetection,
    loadFailureAnalytics,
    loadFlakyTests,
    loadFlakyTrends,
    loadRootCauseIntelligence,
    loadCorrelationData
  ]);
  
  // Automatic dashboard refresh every 10 seconds
    useEffect(() => {
    const intervalId = setInterval(() => {
        loadDashboard(false);
      }, 10000);

      return () => {
        clearInterval(intervalId);
      };
    }, [loadDashboard]);

  // Refresh all dashboard data
  const refreshDashboard = () => {
    loadDashboard();
    loadFailureDetection();
    loadFailureAnalytics(appliedAnalyticsFilters);
    loadFlakyTests();
    loadFlakyTrends();
    loadRootCauseIntelligence();
    loadCorrelationData();
  };

  // Fetch test results
  const fetchRunTests = useCallback(async (run) => {
    const project = encodeURIComponent(getProject(run));
    const runId = encodeURIComponent(getRunId(run));

    const response = await fetch(
      `${API_URL}/api/test-runs/${project}/${runId}/tests`
    );

    if (!response.ok) {
      throw new Error("Unable to load test details.");
    }

    const data = await response.json();
    const tests = data.tests ?? data.results ?? [];

    if (!Array.isArray(tests)) {
      throw new Error("Unexpected test details API response.");
    }

    return tests;
  }, []);

  // Fetch backend failure analysis
  const fetchRunAnalysis = useCallback(async (run) => {
    const project = encodeURIComponent(getProject(run));
    const runId = encodeURIComponent(getRunId(run));

    const response = await fetch(
      `${API_URL}/api/test-runs/${project}/${runId}/analysis`
    );

    if (!response.ok) {
      throw new Error("Unable to load failure analysis.");
    }

    const data = await response.json();

    return Array.isArray(data.analyses)
      ? data.analyses
      : [];
  }, []);

  // View or hide test details
  const viewTestDetails = async (run) => {
    if (
      selectedRun &&
      getRunId(selectedRun) === getRunId(run) &&
      getProject(selectedRun) === getProject(run)
    ) {
      setSelectedRun(null);
      setTestDetails([]);
      setRunAnalyses([]);
      setExpandedFailure(null);
      setDetailsError("");
      return;
    }

    setSelectedRun(run);
    setActiveSubMenu("test-details");
    setTestDetails([]);
    setRunAnalyses([]);
    setDetailsError("");
    setExpandedFailure(null);
    setDetailsLoading(true);

    try {
      const tests = await fetchRunTests(run);
      setTestDetails(tests);

      try {
        const analyses = await fetchRunAnalysis(run);
        setRunAnalyses(analyses);
      } catch (analysisError) {
        console.error(
          "Unable to load backend failure analysis:",
          analysisError
        );
        setRunAnalyses([]);
      }
    } catch (err) {
      setDetailsError(
        err.message || "Unable to load test results."
      );
    } finally {
      setDetailsLoading(false);
    }
  };

  // Automatically find a run containing the selected status
  useEffect(() => {
    if (statusFilter === "all" || runs.length === 0) {
      return;
    }

    let cancelled = false;

    async function findMatchingRun() {
      setSelectedRun(null);
      setTestDetails([]);
      setRunAnalyses([]);
      setDetailsError("");
      setExpandedFailure(null);
      setDetailsLoading(true);

      try {
        const frameworkRuns = runs.filter((run) => {
          return (
            frameworkFilter === "all" ||
            getFramework(run) === frameworkFilter
          );
        });

        for (const run of frameworkRuns) {
          if (cancelled) return;

          try {
            const tests = await fetchRunTests(run);

            const matchingTests = tests.filter((test) =>
              matchesStatus(test, statusFilter)
            );

            if (matchingTests.length > 0) {
              let analyses = [];

              try {
                analyses = await fetchRunAnalysis(run);
              } catch (analysisError) {
                console.error(
                  "Unable to load advanced failure analysis:",
                  analysisError
                );
              }

              if (!cancelled) {
                setSelectedRun(run);
                setTestDetails(tests);
                setRunAnalyses(analyses);
              }

              return;
            }
          } catch (runError) {
            console.error(
              "Unable to inspect run:",
              getRunId(run),
              runError
            );
          }
        }

        if (!cancelled) {
          setSelectedRun(null);
          setTestDetails([]);
          setRunAnalyses([]);
        }
      } catch (err) {
        if (!cancelled) {
          setDetailsError(
            "Unable to find matching test results."
          );
        }
      } finally {
        if (!cancelled) {
          setDetailsLoading(false);
        }
      }
    }

    findMatchingRun();

    return () => {
      cancelled = true;
    };
  }, [
    statusFilter,
    frameworkFilter,
    runs,
    fetchRunTests,
    fetchRunAnalysis
  ]);

  
  // Filter runs by framework and test status

  const filteredRuns = useMemo(() => {
  return runs.filter((run) => {
    // Framework filter
    const matchesFramework =
      frameworkFilter === "all" ||
      getFramework(run) === frameworkFilter;

    // Status filter
    const statusCounts = {
      passed: Number(run.passed ?? run.passed_tests ?? 0),
      failed: Number(run.failed ?? run.failed_tests ?? 0),
      skipped: Number(run.skipped ?? run.skipped_tests ?? 0),
      flaky: Number(run.flaky ?? run.flaky_tests ?? 0),
      timed_out: Number(run.timed_out ?? run.timed_out_tests ?? 0),
      error: Number(run.error ?? run.error_tests ?? 0),
    };

    const matchesSelectedStatus =
      statusFilter === "all" ||
      (statusCounts[statusFilter] ?? 0) > 0;

    // Search by project name or run ID
    const searchText = runSearch.trim().toLowerCase();

    const matchesSearch =
      searchText === "" ||
      getProject(run).toLowerCase().includes(searchText) ||
      String(getRunId(run)).toLowerCase().includes(searchText);

    return (
      matchesFramework &&
      matchesSelectedStatus &&
      matchesSearch
    );
  });
  }, [runs, frameworkFilter, statusFilter, runSearch]);

  // Sort filtered test runs by actual execution timestamp
  const sortedRuns = useMemo(() => {
  const data = [...filteredRuns];

  const getRunTimestamp = (run) => {
    const timestamp = Date.parse(run.created_at);
    return Number.isNaN(timestamp) ? null : timestamp;
  };

  switch (sortBy) {
    case "oldest":
      return data.sort((a, b) => {
        const timeA = getRunTimestamp(a);
        const timeB = getRunTimestamp(b);

        if (timeA === null && timeB === null) return 0;
        if (timeA === null) return 1;
        if (timeB === null) return -1;

        return timeA - timeB;
      });

    case "failed":
      return data.sort(
        (a, b) =>
          Number(b.failed ?? b.failed_tests ?? 0) -
          Number(a.failed ?? a.failed_tests ?? 0)
      );

    case "passed":
      return data.sort(
        (a, b) =>
          Number(b.passed ?? b.passed_tests ?? 0) -
          Number(a.passed ?? a.passed_tests ?? 0)
      );

    case "total":
      return data.sort(
        (a, b) =>
          Number(b.total_tests ?? b.total ?? 0) -
          Number(a.total_tests ?? a.total ?? 0)
      );

    case "newest":
    default:
      return data.sort((a, b) => {
        const timeA = getRunTimestamp(a);
        const timeB = getRunTimestamp(b);

        if (timeA === null && timeB === null) return 0;
        if (timeA === null) return 1;
        if (timeB === null) return -1;

        return timeB - timeA;
      });
  }
    }, [filteredRuns, sortBy]);

    // Pagination
    const totalRuns = sortedRuns.length;
    const totalPages = Math.max(1, Math.ceil(totalRuns / pageSize));

    const paginatedRuns = useMemo(() => {
      const startIndex = (currentPage - 1) * pageSize;

      return sortedRuns.slice(startIndex, startIndex + pageSize);
    }, [sortedRuns, currentPage, pageSize]);

    const startRecord = totalRuns === 0
      ? 0
      : (currentPage - 1) * pageSize + 1;

    const endRecord = Math.min(currentPage * pageSize, totalRuns);

    const resetRunFilters = () => {
      setFrameworkFilter("all");
      setStatusFilter("all");
      setRunSearch("");
    };

  // Filter tests by status
  const filteredTestDetails = useMemo(() => {
    return testDetails.filter((test) =>
      matchesStatus(test, statusFilter)
    );
  }, [testDetails, statusFilter]);

  
  // Dashboard totals - normalized execution status counts
  const totals = useMemo(() => {
    const runTotals = runs.reduce(
      (acc, run) => {
        const counts = normalizeExecutionCounts(run);

        acc.totalTests += counts.totalTests;
        acc.passed += counts.passed;
        acc.failed += counts.failed;
        acc.error += counts.error;
        acc.timedOut += counts.timedOut;
        acc.skipped += counts.skipped;
        acc.flaky += counts.flaky;
        acc.unknown += counts.unknown;
        acc.statusTotal += counts.statusTotal;

        return acc;
      },
      {
        totalTests: 0,
        passed: 0,
        failed: 0,
        error: 0,
        timedOut: 0,
        skipped: 0,
        flaky: 0,
        unknown: 0,
        statusTotal: 0
      }
    );

    const totalRuns = getNumber(
      summary.total_runs,
      summary.total_test_runs,
      runs.length
    );

    const totalTests = getNumber(
      summary.total_tests,
      runTotals.totalTests
    );

    const passRate =
      totalTests > 0
        ? (runTotals.passed / totalTests) * 100
        : 0;

    return {
      totalRuns,
      totalTests,
      passed: runTotals.passed,
      failed: runTotals.failed,
      error: runTotals.error,
      timedOut: runTotals.timedOut,
      skipped: runTotals.skipped,
      flaky: runTotals.flaky,
      unknown: runTotals.unknown,
      statusTotal: runTotals.statusTotal,
      reconciliationDifference: totalTests - runTotals.statusTotal,
      isReconciled: totalTests === runTotals.statusTotal,
      passRate
    };
  }, [runs, summary]);


    // Dashboard: Execution Health Intelligence
  const dashboardHealth = useMemo(() => {
    if (totals.totalTests === 0) {
      return {
        status: "No Data",
        message: "No test execution data available.",
        className: "no-data"
      };
    }

    if (totals.passRate >= 90) {
      return {
        status: "Healthy",
        message: "Test execution is performing well.",
        className: "healthy"
      };
    }

    if (totals.passRate >= 70) {
      return {
        status: "Warning",
        message: "Some test failures need investigation.",
        className: "warning"
      };
    }

    return {
      status: "Critical",
      message: "High failure rate detected. Immediate investigation required.",
      className: "critical"
    };
  }, [totals.totalTests, totals.passRate]);
        // Dashboard: Failure Rate Intelligence
      
        const dashboardFailureMetrics = useMemo(() => {
          const total = totals.totalTests;

          const totalFailures =
            totals.failed + totals.error + totals.timedOut;

          return {
            failureRate:
              total > 0 ? (totalFailures / total) * 100 : 0,

            totalFailures,

            skippedRate:
              total > 0 ? (totals.skipped / total) * 100 : 0,

            passedRate:
              total > 0 ? (totals.passed / total) * 100 : 0,

            hasData: total > 0
          };
        }, [totals]);

        // Dashboard: Failure Trend Analysis
      const dashboardFailureTrend = useMemo(() => {
        const completedRuns = runs
          .map((run) => {
            const timestamp = Date.parse(run.created_at ?? "");
            const totalTests = getNumber(run.total_tests, run.total);
            const resultCount = getNumber(run.result_count, 0);
            const failedTests = getNumber(run.failed, run.failed_tests);
            

            return {
              timestamp,
              totalTests,
              resultCount,
              failedTests
            };
          })
          .filter(
              (run) =>
                Number.isFinite(run.timestamp) &&
                run.totalTests > 0 &&
                run.resultCount >= run.totalTests
            )
          .sort((a, b) => a.timestamp - b.timestamp);

        const latestRuns = completedRuns.slice(-5);
        const previousRuns = completedRuns.slice(-10, -5);

        const calculateFailureRate = (periodRuns) => {
          const totalTests = periodRuns.reduce(
            (sum, run) => sum + run.totalTests,
            0
          );

          const failedTests = periodRuns.reduce(
            (sum, run) => sum + run.failedTests,
            0
          );

          return totalTests > 0
            ? (failedTests / totalTests) * 100
            : 0;
        };

        if (latestRuns.length < 5 || previousRuns.length < 5) {
          return {
            status: "Insufficient Data",
            message: "At least 10 completed runs are required to compare two periods.",
            latestRate: calculateFailureRate(latestRuns),
            previousRate: null,
            difference: null,
            latestRunCount: latestRuns.length,
            previousRunCount: previousRuns.length
          };
        }

        const latestRate = calculateFailureRate(latestRuns);
        const previousRate = calculateFailureRate(previousRuns);
        const difference = latestRate - previousRate;

          let status = "Stable";
          let message = "Failure rate is relatively stable.";

          if (difference < -1) {
          status = "Improving";
          message = "Failure rate has decreased compared with the previous period.";
          } else if (difference > 1) {
          status = "Worsening";
          message = "Failure rate has increased compared with the previous period.";
          }

          return {
          status,
          message,
          latestRate,
          previousRate,
          difference,
          latestRunCount: latestRuns.length,
          previousRunCount: previousRuns.length
        };
          }, [runs]);
          // Dashboard: Failure Trend Drill-down Data
            const dashboardFailureTrendRuns = useMemo(() => {
            const completedRuns = runs
              .filter((run) => {
                const timestamp = Date.parse(run.created_at ?? "");
                const totalTests = getNumber(run.total_tests, run.total);
                const resultCount = getNumber(run.result_count, 0);

                return (
                  Number.isFinite(timestamp) &&
                  totalTests > 0 &&
                  resultCount >= totalTests
                );
              })
              .sort(
                (a, b) =>
                  Date.parse(a.created_at) - Date.parse(b.created_at)
              );

            return {
              previousRuns: completedRuns.slice(-10, -5),
              latestRuns: completedRuns.slice(-5)
            };
          }, [runs]);
  // Dashboard: Latest 5 Test Runs
    const dashboardRecentRuns = useMemo(() => {
          return [...runs]
        .sort((a, b) => {
        const timeA = Date.parse(a.created_at ?? "");
        const timeB = Date.parse(b.created_at ?? "");

        return (
          (Number.isFinite(timeB) ? timeB : 0) -
          (Number.isFinite(timeA) ? timeA : 0)
        );
      })
      .slice(0, 5);
  }, [runs]);

  
  // Dashboard: Framework-wise execution statistics
  const dashboardFrameworkStats = useMemo(() => {
    const stats = {};

    runs.forEach((run) => {
      const framework = getFramework(run);
      const counts = normalizeExecutionCounts(run);

      if (!stats[framework]) {
        stats[framework] = {
          framework,
          totalRuns: 0,
          totalTests: 0,
          passed: 0,
          failed: 0,
          skipped: 0,
          error: 0,
          timedOut: 0,
          flaky: 0,
          unknown: 0,
          statusTotal: 0,
          reconciliationErrors: 0
        };
      }

      const item = stats[framework];

      item.totalRuns += 1;
      item.totalTests += counts.totalTests;
      item.passed += counts.passed;
      item.failed += counts.failed;
      item.skipped += counts.skipped;
      item.error += counts.error;
      item.timedOut += counts.timedOut;
      item.flaky += counts.flaky;
      item.unknown += counts.unknown;
      item.statusTotal += counts.statusTotal;

      if (!counts.isReconciled) {
        item.reconciliationErrors += 1;
      }
    });

    return Object.values(stats);
  }, [runs]);


  // Dashboard: Recent failed runs
  const dashboardFailedRuns = useMemo(() => {
    return [...runs]
      .filter((run) =>
        getNumber(run.failed, run.failed_tests) > 0
      )
      .sort((a, b) => {
        const timeA = Date.parse(a.created_at ?? "");
        const timeB = Date.parse(b.created_at ?? "");

        return (
          (Number.isFinite(timeB) ? timeB : 0) -
          (Number.isFinite(timeA) ? timeA : 0)
        );
      })
      .slice(0, 5);
  }, [runs]);
  // Count failures in selected run
  const failureCount = testDetails.filter((test) =>
    isFailureStatus(test.status)
  ).length;

  const isSelected = (run) =>
    selectedRun &&
    getRunId(selectedRun) === getRunId(run) &&
    getProject(selectedRun) === getProject(run);

  const toggleFailureDetails = (testId) => {
    setExpandedFailure((current) =>
      current === testId ? null : testId
    );
  };

  // Analytics calculations
  const analytics = failureAnalytics || {};

  const statusData = analytics.status_distribution || {};
  const categoryData = analytics.category_distribution || [];
  const frameworkData = analytics.framework_distribution || [];
  const trendData = analytics.failure_trends || [];
  const frequentFailures = analytics.frequent_failures || [];
  const retryCandidates = analytics.retry_candidates || [];

  const maxTrendFailures = Math.max(
    1,
    ...trendData.map((item) => Number(item.total_failures) || 0)
  );

  const maxCategoryFailures = Math.max(
    1,
    ...categoryData.map((item) => Number(item.total) || 0)
  );

  const maxFrameworkFailures = Math.max(
    1,
    ...frameworkData.map((item) => Number(item.total) || 0)
  );

  // Helper for trend direction labels
  const getTrendLabel = (direction) => {
    const labels = {
      improving: "Improving",
      worsening: "Worsening",
      stable: "Stable",
      baseline: "Baseline",
      insufficient_data: "Insufficient Data"
    };

    return labels[direction] || direction || "Not Available";
  };

  const getTrendClass = (direction) => {
    if (direction === "improving") return "improving";
    if (direction === "worsening") return "worsening";
    if (direction === "stable") return "stable";
    return "neutral";
  };

  return (
    <div className="app">

      {/* Header */}

      <header className="dashboard-header">
        <div>
          <h1>Unified QA Intelligence Platform</h1>
         <p className="last-updated">
            Last Updated:{" "}
            {lastUpdated
              ? lastUpdated.toLocaleTimeString()
              : "Waiting for first refresh..."}
            {" | "}Auto Refresh: 10 seconds
        </p>
        </div>

        <button
          className="refresh-button"
          onClick={refreshDashboard}
          disabled={
            loading ||
            failureDetectionLoading ||
            failureAnalyticsLoading ||
            flakyTestsLoading ||
            flakyTrendsLoading
          }
        >
          {loading ||
            failureDetectionLoading ||
            failureAnalyticsLoading ||
            flakyTestsLoading ||
            flakyTrendsLoading
            ? "Refreshing..."
            : "Refresh Dashboard"}
        </button>
      </header>

      {error && (
        <div className="error-message">{error}</div>
      )}

     {loading ? (
  <p>Loading dashboard...</p>
) : (
  <div className="workspace-layout">

    {/* LEFT SIDEBAR */}
    <aside className="sidebar">

      <div className="sidebar-title">
        QA Modules
      </div>

      {NAVIGATION.map((menu) => (
        <div className="sidebar-group" key={menu.id}>

          <button
            type="button"
            className={`sidebar-menu-button ${
              activeMenu === menu.id ? "active" : ""
            }`}
            onClick={() => handleMenuClick(menu)}
          >
            <span>{menu.title}</span>

            <span className="sidebar-toggle-icon">
              {expandedMenu === menu.id ? "-" : "+"}
            </span>
          </button>

          {expandedMenu === menu.id && (
            <div className="sidebar-submenu">

              {menu.items.map((item) => (
                <button
                  type="button"
                  key={item.id}
                  className={
                    activeSubMenu === item.id ? "active" : ""
                  }
                  onClick={() =>
                    handleSubMenuClick(menu.id, item.id)
                  }
                >
                  {item.title}
                </button>
              ))}

            </div>
          )}

        </div>
      ))}

    </aside>

    {/* MAIN CONTENT */}
    <main className="main-content">

      <h2 className="content-heading">
        {NAVIGATION
          .flatMap((menu) => menu.items)
          .find((item) => item.id === activeSubMenu)?.title
          || "Dashboard"}
      </h2>
          <div hidden={activeSubMenu !== "api-automation"}>
            <APIAutomation />
          </div>
         <div hidden={activeSubMenu !== "requirement-traceability"}>
            <RequirementTraceability />
          </div>
          <div hidden={activeSubMenu !== "requirement-review"}>
            <RequirementReview projectId={1} />
          </div>
          <div hidden={activeSubMenu !== "requirement-import-history"}>
            <RequirementImportHistory />
          </div>
         <div hidden={activeSubMenu !== "test-data-intelligence"}>
            <TestDataIntelligence selectedProject={activeAnalysisProject} />
          </div>
          <div hidden={activeSubMenu !== "import-playwright-report"}>
            <PlaywrightReportUpload
              onImportSuccess={() => loadDashboard(false)}
            />
          </div>
          <div hidden={activeSubMenu !== "test-data-generator"}>
            <TestDataGenerator />
          </div>

          <div hidden={activeSubMenu !== "project-registry"}>
            <ProjectRegistry
             onNavigateToService={(destination, project) => {
                const destinationMenu = NAVIGATION.find((menu) =>
                  menu.items.some((item) => item.id === destination)
                );

                if (destinationMenu) {
                  setActiveAnalysisProject(project || null);
                  handleSubMenuClick(destinationMenu.id, destination);
                }
              }}
            />
          </div>

          <div hidden={activeSubMenu !== "project-understanding"}>
            <ProjectUnderstanding selectedProject={activeAnalysisProject} />
          </div>
          <div hidden={activeSubMenu !== "analysis-workspace"}>
            <GuidedAnalysisWorkspace
              selectedProject={activeAnalysisProject}
            />
          </div>
          <div hidden={activeSubMenu !== "requirement-document-upload"}>
            <RequirementDocumentUpload
              projectId={1}
              onOpenReview={() => setActiveSubMenu("requirement-review")}
            />
          </div>
          {/* Summary Cards */}
          
          <section
            className="summary-grid"
            hidden={activeSubMenu !== "overview"}
          >
            <div className="summary-card">
              <h3>Total Runs</h3>
              <h2>{totals.totalRuns}</h2>
            </div>

            <div className="summary-card">
              <h3>Total Tests</h3>
              <h2>{totals.totalTests}</h2>
            </div>

            <div className="summary-card">
              <h3>Passed</h3>
              <h2>{totals.passed}</h2>
            </div>

            <div className="summary-card">
              <h3>Failed</h3>
              <h2>{totals.failed}</h2>
            </div>

            <div className="summary-card">
              <h3>Error</h3>
              <h2>{totals.error}</h2>
            </div>

            <div className="summary-card">
              <h3>Timed Out</h3>
              <h2>{totals.timedOut}</h2>
            </div>

            <div className="summary-card">
              <h3>Skipped</h3>
              <h2>{totals.skipped}</h2>
            </div>

            <div className="summary-card">
              <h3>Flaky</h3>
              <h2>{totals.flaky}</h2>
            </div>

            <div className="summary-card">
              <h3>Unknown</h3>
              <h2>{totals.unknown}</h2>
            </div>

            <div className="summary-card">
              <h3>Pass Rate</h3>
              <h2>{totals.passRate.toFixed(1)}%</h2>
            </div>
          </section>

                    
          {/* Dashboard Execution Health */}
          <section
            className="dashboard-health-section"
            hidden={activeSubMenu !== "overview"}
          >
            <div className="health-overview-header">
              <div>
                <h2>Execution Health</h2>
                <p>
                  Overall Pass Rate:{" "}
                  <strong>{totals.passRate.toFixed(1)}%</strong>
                </p>
              </div>

              <div className={`dashboard-health-status ${dashboardHealth.className}`}>
                <span className="health-status-label">Execution Status</span>
                <strong>{dashboardHealth.status}</strong>
                <p>{dashboardHealth.message}</p>
              </div>
            </div>
          </section>

          {/* Dashboard: Failure Rate Intelligence */}
          <section
            className="dashboard-failure-intelligence"
            hidden={activeSubMenu !== "overview"}
          >
            <h2>Failure Rate Intelligence</h2>

            {!dashboardFailureMetrics.hasData ? (
              <p>No failure metrics available.</p>
            ) : (
              <div className="failure-intelligence-grid">

                <div className="failure-intelligence-card">
                  <span>Failure Rate</span>
                  <strong className="failure-rate-value">
                    {dashboardFailureMetrics.failureRate.toFixed(1)}%
                  </strong>
                  <small>
                    {dashboardFailureMetrics.totalFailures} failures
                    ({totals.failed} failed, {totals.error} errors,
                    {totals.timedOut} timed out) out of {totals.totalTests} tests
                  </small>
                </div>

                <div className="failure-intelligence-card">
                  <span>Skipped Rate</span>
                  <strong className="skipped-rate-value">
                    {dashboardFailureMetrics.skippedRate.toFixed(1)}%
                  </strong>
                  <small>{totals.skipped} skipped tests</small>
                </div>

                <div className="failure-intelligence-card">
                  <span>Passed Rate</span>
                  <strong className="passed-rate-value">
                    {dashboardFailureMetrics.passedRate.toFixed(1)}%
                  </strong>
                  <small>{totals.passed} passed tests</small>
                </div>

              </div>
            )}
          </section>
          {/* Dashboard: Failure Trend Analysis */}
           <section
                className="dashboard-distribution-section"
                hidden={activeSubMenu !== "overview"}
              >
            <details className="dashboard-collapsible">
               <summary>
                    <span>Failure Trend Analysis</span>
                    <span className="collapse-hint">Expand / Collapse</span>
                  </summary>
            <h2>Failure Trend Analysis</h2>

            <p className="dashboard-trend-description">
              Comparison of the latest 5 completed runs with the previous 5 completed runs.
            </p>

            <div className="dashboard-trend-grid">
              <div className="dashboard-trend-card">
                <span>Previous 5 Runs Failure Rate</span>
                <strong>
                  {dashboardFailureTrend.previousRate === null
                    ? "N/A"
                    : `${dashboardFailureTrend.previousRate.toFixed(1)}%`}
                </strong>
                <small>
                  {dashboardFailureTrend.previousRunCount} completed runs
                </small>
              </div>

              <div className="dashboard-trend-card">
                <span>Latest 5 Runs Failure Rate</span>
                <strong>
                  {dashboardFailureTrend.latestRate.toFixed(1)}%
                </strong>
                <small>
                  {dashboardFailureTrend.latestRunCount} completed runs
                </small>
              </div>

              <div className="dashboard-trend-card">
                <span>Failure Rate Change</span>
                <strong>
                  {dashboardFailureTrend.difference === null
                    ? "N/A"
                    : `${dashboardFailureTrend.difference > 0 ? "+" : ""}${dashboardFailureTrend.difference.toFixed(1)} pp`}
                </strong>
                <small>Compared with previous period</small>
              </div>
            </div>

            <div className={`dashboard-trend-status ${dashboardFailureTrend.status.toLowerCase().replaceAll(" ", "-")}`}>
              <span>Trend Status</span>
              <strong>{dashboardFailureTrend.status}</strong>
              <p>{dashboardFailureTrend.message}</p>
            </div>
                        {/* Dashboard: Failure Trend Drill-down */}
            <div className="dashboard-trend-drilldown">

              {/* Previous 5 Runs */}
              <div className="dashboard-trend-run-list">
                <h3>Previous 5 Completed Runs</h3>

                {dashboardFailureTrendRuns.previousRuns.length === 0 ? (
                  <p>No previous completed runs available.</p>
                ) : (
                  <div className="table-container">
                    <table className="runs-table">
                      <thead>
                        <tr>
                          <th>Project</th>
                          <th>Run ID</th>
                          <th>Framework</th>
                          <th>Timestamp</th>
                          <th>Failed Tests</th>
                          <th>Action</th>
                        </tr>
                      </thead>

                      <tbody>
                        {dashboardFailureTrendRuns.previousRuns.map((run, index) => (
                          <tr key={`${getProject(run)}-${getRunId(run)}-previous-${index}`}>
                            <td>{getProject(run)}</td>
                            <td>{getRunId(run)}</td>
                            <td>{formatFramework(getFramework(run))}</td>
                            <td>
                              {run.created_at
                                ? new Date(run.created_at).toLocaleString()
                                : "Not available"}
                            </td>
                            <td>{getNumber(run.failed, run.failed_tests)}</td>
                            <td>
                              <button
                                className="view-button"
                                onClick={() => viewTestDetails(run)}
                              >
                                View Details
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* Latest 5 Runs */}
              <div className="dashboard-trend-run-list">
                <h3>Latest 5 Completed Runs</h3>

                {dashboardFailureTrendRuns.latestRuns.length === 0 ? (
                  <p>No latest completed runs available.</p>
                ) : (
                  <div className="table-container">
                    <table className="runs-table">
                      <thead>
                        <tr>
                          <th>Project</th>
                          <th>Run ID</th>
                          <th>Framework</th>
                          <th>Timestamp</th>
                          <th>Failed Tests</th>
                          <th>Action</th>
                        </tr>
                      </thead>

                      <tbody>
                        {dashboardFailureTrendRuns.latestRuns.map((run, index) => (
                          <tr key={`${getProject(run)}-${getRunId(run)}-latest-${index}`}>
                            <td>{getProject(run)}</td>
                            <td>{getRunId(run)}</td>
                            <td>{formatFramework(getFramework(run))}</td>
                            <td>
                              {run.created_at
                                ? new Date(run.created_at).toLocaleString()
                                : "Not available"}
                            </td>
                            <td>{getNumber(run.failed, run.failed_tests)}</td>
                            <td>
                              <button
                                className="view-button"
                                onClick={() => viewTestDetails(run)}
                              >
                                View Details
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

            </div>
            </details>
          </section>

        <div className="dashboard-summary-row"></div>
          {/* Dashboard: Pass / Fail Distribution */}
            <section
                className="dashboard-distribution-section"
                hidden={activeSubMenu !== "overview"}
              >
                <details className="dashboard-collapsible">
                  <summary>
                    <span>Test Result Distribution</span>
                    <span className="collapse-hint">Expand / Collapse</span>
                  </summary>
              <h2>Test Result Distribution</h2>

              <div className="distribution-summary">
                <span>
                  Total Tests: <strong>{totals.totalTests}</strong>
                </span>
                <span>
                  Pass Rate: <strong>{totals.passRate.toFixed(1)}%</strong>
                </span>
              </div>

              <div
                className="distribution-track"
                role="img"
                aria-label={`Passed ${totals.passed}, Failed ${totals.failed}, Skipped ${totals.skipped}`}
              >
                <div
                  className="distribution-segment passed"
                  style={{
                    width: `${
                      totals.totalTests > 0
                        ? (totals.passed / totals.totalTests) * 100
                        : 0
                    }%`
                  }}
                />

                <div
                  className="distribution-segment failed"
                  style={{
                    width: `${
                      totals.totalTests > 0
                        ? (totals.failed / totals.totalTests) * 100
                        : 0
                    }%`
                  }}
                />

                <div
                  className="distribution-segment skipped"
                  style={{
                    width: `${
                      totals.totalTests > 0
                        ? (totals.skipped / totals.totalTests) * 100
                        : 0
                    }%`
                  }}
                />
              </div>

              <div className="distribution-legend">
                <span>
                  <i className="legend-dot passed-dot" />
                  Passed: {totals.passed}
                </span>

                <span>
                  <i className="legend-dot failed-dot" />
                  Failed: {totals.failed}
                </span>

                <span>
                  <i className="legend-dot skipped-dot" />
                  Skipped: {totals.skipped}
                </span>
              </div>
           </details>
          </section>
          {/* Dashboard Framework Summary */}
          <section
            className="dashboard-framework-section"
            hidden={activeSubMenu !== "overview"}
          >
            <details className="dashboard-collapsible">
              <summary>
                <span>Framework Execution Summary</span>
                <span className="collapse-hint">Expand / Collapse</span>
              </summary>

            {dashboardFrameworkStats.length === 0 ? (
              <p>No framework execution data available.</p>
            ) : (
              <div className="table-container">
                <table className="runs-table">
                  
                  <thead>
                    <tr>
                      <th>Framework</th>
                      <th>Total Runs</th>
                      <th>Total Tests</th>
                      <th>Passed</th>
                      <th>Failed</th>
                      <th>Error</th>
                      <th>Timed Out</th>
                      <th>Skipped</th>
                      <th>Flaky</th>
                      <th>Unknown</th>
                    </tr>
                  </thead>

                  <tbody>
                    {dashboardFrameworkStats.map((item) => (
                      <tr key={item.framework}>
                        <td>{formatFramework(item.framework)}</td>
                        <td>{item.totalRuns}</td>
                        <td>{item.totalTests}</td>
                        <td>{item.passed}</td>
                        <td>{item.failed}</td>
                        <td>{item.error}</td>
                        <td>{item.timedOut}</td>
                        <td>{item.skipped}</td>
                        <td>{item.flaky}</td>
                        <td>{item.unknown}</td>
                      </tr>
                    ))}
                  </tbody>

                </table>
              </div>
            )}
            </details>
          </section>
            {/* Dashboard: Framework Comparison */}
          <section
              className="dashboard-comparison-section"
              hidden={activeSubMenu !== "overview"}
            >
              <details className="dashboard-collapsible">
                <summary>
                  <span>Framework Performance Comparison</span>
                  <span className="collapse-hint">Expand / Collapse</span>
                </summary>

            {dashboardFrameworkStats.length === 0 ? (
              <p>No framework comparison data available.</p>
              ) : (
              <div className="framework-comparison-grid">
                
                  {dashboardFrameworkStats.map((item) => {
                    const rateFor = (count) =>
                      item.totalTests > 0
                        ? (count / item.totalTests) * 100
                        : 0;

                    const passRate = rateFor(item.passed);

                    const failureRate = rateFor(
                      item.failed + item.error + item.timedOut
                    );

                    const skippedRate = rateFor(item.skipped);
                    const flakyRate = rateFor(item.flaky);
                    const errorRate = rateFor(item.error);
                    const timedOutRate = rateFor(item.timedOut);
                    const failedRate = rateFor(item.failed);
                    const unknownRate = rateFor(item.unknown);

                    return (
                      <div
                        className="framework-comparison-card"
                        key={item.framework}
                      >
                        <h3>{formatFramework(item.framework)}</h3>

                        <div className="framework-pass-rate">
                          {passRate.toFixed(1)}%
                          <span> Pass Rate</span>
                        </div>

                        <div className="framework-progress-track">
                          <div
                            className="framework-progress-passed"
                            style={{ width: `${passRate}%` }}
                            title={`Passed: ${item.passed}`}
                          />

                          <div
                            className="framework-progress-failed"
                            style={{ width: `${failedRate}%` }}
                            title={`Failed: ${item.failed}`}
                          />

                          <div
                            className="framework-progress-error"
                            style={{ width: `${errorRate}%` }}
                            title={`Error: ${item.error}`}
                          />

                          <div
                            className="framework-progress-timeout"
                            style={{ width: `${timedOutRate}%` }}
                            title={`Timed Out: ${item.timedOut}`}
                          />

                          <div
                            className="framework-progress-skipped"
                            style={{ width: `${skippedRate}%` }}
                            title={`Skipped: ${item.skipped}`}
                          />

                          <div
                            className="framework-progress-flaky"
                            style={{ width: `${flakyRate}%` }}
                            title={`Flaky: ${item.flaky}`}
                          />

                          <div
                            className="framework-progress-unknown"
                            style={{ width: `${unknownRate}%` }}
                            title={`Unknown: ${item.unknown}`}
                          />
                        </div>

                        <div className="framework-comparison-legend">
                          <span>Passed</span>
                          <span>Failed</span>
                          <span>Error</span>
                          <span>Timed Out</span>
                          <span>Skipped</span>
                          <span>Flaky</span>
                          <span>Unknown</span>
                        </div>

                        <div className="framework-comparison-metrics">
                          <div>
                            <span>Total Runs</span>
                            <strong>{item.totalRuns}</strong>
                          </div>

                          <div>
                            <span>Total Tests</span>
                            <strong>{item.totalTests}</strong>
                          </div>

                          <div>
                            <span>Pass Rate</span>
                            <strong className="framework-passed-text">
                              {passRate.toFixed(1)}%
                            </strong>
                          </div>

                          <div>
                            <span>Failure Rate</span>
                            <strong className="framework-failed-text">
                              {failureRate.toFixed(1)}%
                            </strong>
                          </div>

                          <div>
                            <span>Passed</span>
                            <strong className="framework-passed-text">
                              {item.passed}
                            </strong>
                          </div>

                          <div>
                            <span>Failed</span>
                            <strong className="framework-failed-text">
                              {item.failed}
                            </strong>
                          </div>

                          <div>
                            <span>Error</span>
                            <strong>{item.error}</strong>
                          </div>

                          <div>
                            <span>Timed Out</span>
                            <strong>{item.timedOut}</strong>
                          </div>

                          <div>
                            <span>Skipped</span>
                            <strong className="framework-skipped-text">
                              {item.skipped}
                            </strong>
                          </div>

                          <div>
                            <span>Flaky</span>
                            <strong>{item.flaky}</strong>
                          </div>

                          <div>
                            <span>Unknown</span>
                            <strong>{item.unknown}</strong>
                          </div>
                        </div>
                      </div>
                    );
                  })}

              </div>
            )}
              </details>
          </section>
           {/* Dashboard: Latest 5 Test Runs */}
          <section
              className="dashboard-recent-runs-section"
              hidden={activeSubMenu !== "overview"}
            >
              <details className="dashboard-collapsible">
                <summary>
                  <span>Latest 5 Test Runs</span>
                  <span className="collapse-hint">Expand / Collapse</span>
                </summary>

            {dashboardRecentRuns.length === 0 ? (
              <p>No test runs available yet.</p>
            ) : (
              <div className="table-container">
                <table className="runs-table">
                  <thead>
                    <tr>
                      <th>Project</th>
                      <th>Run ID</th>
                      <th>Framework</th>
                      <th>Total Tests</th>
                      <th>Passed</th>
                      <th>Failed</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>

                  <tbody>
                    {dashboardRecentRuns.map((run, index) => {
                      const totalTests = getNumber(
                        run.total_tests,
                        run.total
                      );

                      const passed = getNumber(
                        run.passed,
                        run.passed_tests
                      );

                      const failed = getNumber(
                        run.failed,
                        run.failed_tests
                      );

                      const skipped = getNumber(
                        run.skipped,
                        run.skipped_tests
                      );

                      
                      const errorCount = getNumber(run.error, run.error_tests);
                      const timedOut = getNumber(run.timed_out, run.timed_out_tests);
                      const flaky = getNumber(run.flaky, run.flaky_tests);
                      const failedOnly = getNumber(
                        run.failed_only,
                        Math.max(0, failed - errorCount - timedOut)
                      );

                      const runStatus =
                          failedOnly > 0
                            ? "Failed"
                            : errorCount > 0
                              ? "Error"
                              : timedOut > 0
                                ? "Timed Out"
                                : flaky > 0
                                  ? "Flaky"
                                  : totalTests > 0 && passed + skipped >= totalTests
                                    ? "Passed"
                                    : "In Progress / Unknown";

                        return (
                        <tr
                          key={`${getProject(run)}-${getRunId(run)}-${index}`}
                        >
                          <td>{getProject(run)}</td>
                          <td>{getRunId(run)}</td>
                          <td>{run.framework ?? "N/A"}</td>
                          <td>{totalTests}</td>
                          <td>{passed}</td>
                          <td>{failed}</td>
                          <td>{runStatus}</td>
                          <td>
                            <button
                              className="view-button"
                              onClick={() => viewTestDetails(run)}
                            >
                              View Tests
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
                      )}
            </details>
          </section>
           {/* Dashboard: Recent Failures */}
          <section
            className="dashboard-recent-failures-section"
            hidden={activeSubMenu !== "overview"}
            >
            <h2>Recent Failure Highlights</h2>

            {dashboardFailedRuns.length === 0 ? (
              <p>No failed runs found. Great work!</p>
            ) : (
              <div className="table-container">
                <table className="runs-table">
                  <thead>
                    <tr>
                      <th>Project</th>
                      <th>Run ID</th>
                      <th>Framework</th>
                      <th>Failed Tests</th>
                      <th>Action</th>
                    </tr>
                  </thead>

                  <tbody>
                    {dashboardFailedRuns.slice(0, 3).map((run, index) => (
                      <tr
                        key={`${getProject(run)}-${getRunId(run)}-${index}`}
                      >
                        <td>{getProject(run)}</td>
                        <td>{getRunId(run)}</td>
                        <td>{run.framework ?? "N/A"}</td>
                        <td>
                          {getNumber(run.failed, run.failed_tests)}
                        </td>
                        <td>
                          <button
                            className="view-button"
                            onClick={() => viewTestDetails(run)}
                          >
                            Investigate
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
          {/* Failure Detection */}
          <section
              className="failure-detection-section"
              hidden={activeSubMenu !== "duplicate-detection"}
            >

            <h2>Duplicate Failure Detection</h2>

            {failureDetectionLoading ? (
              <p>Loading failure detection data...</p>
            ) : failureDetectionError ? (
              <p className="error-message">
                {failureDetectionError}
              </p>
            ) : failureGroups.length === 0 ? (
              <p>No duplicate failure groups found.</p>
            ) : (
              failureGroups.map((group) => {
                const runs = Array.isArray(group.runs)
                  ? group.runs
                  : [];

                const frameworkCounts = runs.reduce((counts, run) => {
                  const framework = (run.framework || "unknown").trim();

                  const key = framework.toLowerCase();

                  counts[key] = counts[key] || {
                    name: framework,
                    count: 0
                  };

                  counts[key].count += 1;

                  return counts;
                }, {});

                const frameworks = Array.isArray(group.frameworks)
                  ? group.frameworks
                  : Object.values(frameworkCounts).map((item) => item.name);

                const frameworkColors = {
                  selenium: "framework-selenium",
                  playwright: "framework-playwright",
                  api: "framework-api"
                };

                return (
                  <div
                    className="failure-group-card"
                    key={group.fingerprint}
                  >
                    <div className="failure-group-header">
                      <div>
                        <h3>
                          {group.occurrence_count} Occurrences -{" "}
                          {group.failure_category}
                        </h3>

                        <p>
                          <strong>Unified Failure Group</strong>
                        </p>
                      </div>

                      <span className="unified-failure-badge">
                        {frameworks.length} Framework
                        {frameworks.length !== 1 ? "s" : ""}
                      </span>
                    </div>

                    <p>
                      <strong>Affected Frameworks:</strong>
                    </p>

                    <div className="framework-badge-list">
                      {frameworks.map((framework) => {
                        const key = framework.toLowerCase();

                        return (
                          <span
                            key={key}
                            className={`framework-badge ${
                              frameworkColors[key] || "framework-other"
                            }`}
                          >
                            {framework}
                          </span>
                        );
                      })}
                    </div>

                    <h4>Framework Distribution</h4>

                    <div className="framework-distribution">
                      {Object.entries(frameworkCounts).map(([key, item]) => (
                        <div
                          className="framework-count-row"
                          key={key}
                        >
                          <span>{item.name}</span>
                          <strong>{item.count}</strong>
                        </div>
                      ))}
                    </div>

                    <p>
                      <strong>Error:</strong>{" "}
                      {group.normalized_error}
                    </p>

                    <p>
                      <strong>Unified Fingerprint:</strong>
                    </p>

                    <code className="failure-fingerprint">
                      {group.fingerprint}
                    </code>

                    <details className="failure-execution-details">
                      <summary>
                        View Related Test Executions ({runs.length})
                      </summary>

                      {runs.map((run, index) => {
                        const frameworkFingerprint =
                          run.framework_fingerprint ||
                          group.framework_fingerprints?.[
                            (run.framework || "").toLowerCase()
                          ]?.[0];

                        return (
                          <div
                            className="failure-execution-item"
                            key={`${run.project}-${run.run_id}-${run.test_id}-${index}`}
                          >
                            <h4>{run.test_name}</h4>

                            <p>
                              <strong>Framework:</strong>{" "}
                              {run.framework || "Unknown"}
                            </p>

                            <p>
                              <strong>Project:</strong>{" "}
                              {run.project}
                            </p>

                            <p>
                              <strong>Run ID:</strong>{" "}
                              {run.run_id}
                            </p>

                            <p>
                              <strong>Test ID:</strong>{" "}
                              {run.test_id}
                            </p>

                            <p>
                              <strong>Status:</strong>{" "}
                              {run.status}
                            </p>

                            {frameworkFingerprint && (
                              <p>
                                <strong>Framework Fingerprint:</strong>
                                <br />
                                <code className="failure-fingerprint">
                                  {frameworkFingerprint}
                                </code>
                              </p>
                            )}
                          </div>
                        );
                      })}
                    </details>
                  </div>
                );
              })
            )}

            <h2>Incomplete Failures</h2>

            <p>
              Total incomplete failures:{" "}
              <strong>{incompleteFailures.length}</strong>
            </p>

            {failureDetectionLoading ? (
              <p>Loading incomplete failures...</p>
            ) : incompleteFailures.length === 0 ? (
              <p>No incomplete failures found.</p>
            ) : (
              incompleteFailures.map((failure, index) => (
                <div
                  className="incomplete-failure-card"
                  key={`${failure.project}-${failure.run_id}-${failure.test_id}-${index}`}
                >
                  <h3>{failure.test_name}</h3>

                  <p>
                    <strong>Project:</strong>{" "}
                    {failure.project}
                  </p>

                  <p>
                    <strong>Run ID:</strong>{" "}
                    {failure.run_id}
                  </p>

                  <p>
                    <strong>Test ID:</strong>{" "}
                    {failure.test_id}
                  </p>

                  <p>
                    <strong>Status:</strong>{" "}
                    {failure.status}
                  </p>

                  <p>
                    <strong>Reason:</strong>{" "}
                    {failure.reason}
                  </p>
                </div>
              ))
            )}

          </section>

          {/* Failure Analytics */}
          <section className="analytics-section" hidden={activeSubMenu !== "failure-analytics"}>

            <h2>Failure Analytics & Trends</h2>
                        {/* Failure Analytics Filters */}
            <div className="analytics-filters">

              <div className="filter-group">
                <label>Project</label>
                <select
                  value={analyticsProjectFilter}
                  onChange={(e) => setAnalyticsProjectFilter(e.target.value)}
                >
                  <option value="all">All Projects</option>
                  {[...new Set(
                    runs.map((run) => getProject(run)).filter(
                      (project) => project && project !== "N/A"
                    )
                  )].sort().map((project) => (
                    <option key={project} value={project}>
                      {project}
                    </option>
                  ))}
                </select>
              </div>

              <div className="filter-group">
                <label>Framework</label>
                <select
                  value={analyticsFrameworkFilter}
                  onChange={(e) => setAnalyticsFrameworkFilter(e.target.value)}
                >
                  <option value="all">All Frameworks</option>
                  {[...new Set(
                    runs.map((run) => getFramework(run)).filter(Boolean)
                  )].sort().map((framework) => (
                    <option key={framework} value={framework}>
                      {formatFramework(framework)}
                    </option>
                  ))}
                </select>
              </div>

              <div className="filter-group">
                <label>Start Date</label>
                <input
                  type="date"
                  value={analyticsStartDate}
                  max={analyticsEndDate || undefined}
                  onChange={(e) => setAnalyticsStartDate(e.target.value)}
                />
              </div>

              <div className="filter-group">
                <label>End Date</label>
                <input
                  type="date"
                  value={analyticsEndDate}
                  min={analyticsStartDate || undefined}
                  onChange={(e) => setAnalyticsEndDate(e.target.value)}
                />
              </div>

              <div className="analytics-filter-actions">
                <button onClick={applyAnalyticsFilters}>
                  Apply Filters
                </button>

                <button
                  type="button"
                  onClick={resetAnalyticsFilters}
                >
                  Reset
                </button>
              </div>

            </div>
            {failureAnalyticsLoading ? (
              <p>Loading analytics...</p>
            ) : failureAnalyticsError ? (
              <p className="error-message">
                {failureAnalyticsError}
              </p>
            ) : (
              <>

                {/* Status Distribution */}
                <div className="analytics-status-grid">
                  {Object.entries(statusData).map(([status, count]) => (
                    <div className="analytics-card" key={status}>
                      <h3>{status.replace("_", " ")}</h3>
                      <h2>{count}</h2>
                    </div>
                  ))}
                </div>

                {/* Failure Trends */}
                <div className="analytics-card">
                  <h3>Failure Trends</h3>

                  {trendData.length === 0 ? (
                    <p>No failure trend data available.</p>
                  ) : (
                    trendData.map((item) => (
                      <div
                        className="analytics-bar-row"
                        key={item.date}
                      >
                        <span className="analytics-label">
                          {item.date}
                        </span>

                        <div className="analytics-bar-track">
                          <div
                            className="analytics-bar trend-bar"
                            style={{
                              width: `${(item.total_failures /
                                  maxTrendFailures) *
                                100
                                }%`
                            }}
                          />
                        </div>

                        <strong>{item.total_failures}</strong>
                      </div>
                    ))
                  )}
                </div>

                {/* Category and Framework */}
                <div className="analytics-two-column">

                  <div className="analytics-card">
                    <h3>Failure Categories</h3>

                    {categoryData.length === 0 ? (
                      <p>No category data available.</p>
                    ) : (
                      categoryData.map((item) => (
                        <div
                          className="analytics-bar-row"
                          key={item.category}
                        >
                          <span className="analytics-label">
                            {item.category}
                          </span>

                          <div className="analytics-bar-track">
                            <div
                              className="analytics-bar category-bar"
                              style={{
                                width: `${(item.total /
                                    maxCategoryFailures) *
                                  100
                                  }%`
                              }}
                            />
                          </div>

                          <strong>{item.total}</strong>
                        </div>
                      ))
                    )}
                  </div>

                  <div className="analytics-card">
                    <h3>Framework Distribution</h3>

                    {frameworkData.length === 0 ? (
                      <p>No framework data available.</p>
                    ) : (
                      frameworkData.map((item) => (
                        <div
                          className="analytics-bar-row"
                          key={item.framework}
                        >
                          <span className="analytics-label">
                            {item.framework}
                          </span>

                          <div className="analytics-bar-track">
                            <div
                              className="analytics-bar framework-bar"
                              style={{
                                width: `${(item.total /
                                    maxFrameworkFailures) *
                                  100
                                  }%`
                              }}
                            />
                          </div>

                          <strong>{item.total}</strong>
                        </div>
                      ))
                    )}
                  </div>

                </div>

                {/* Frequent Failures */}
                <div className="analytics-card">
                  <h3>Frequent Failures</h3>

                  {frequentFailures.length === 0 ? (
                    <p>No frequent failures found.</p>
                  ) : (
                    frequentFailures.map((failure) => (
                      <div
                        className="frequent-failure-item"
                        key={failure.fingerprint}
                      >
                        <h4>
                          {failure.category} -{" "}
                          {failure.occurrence_count} Occurrences
                        </h4>

                        <p>
                          <strong>Framework:</strong>{" "}
                          {failure.framework}
                        </p>

                        <p>
                          <strong>Error:</strong>{" "}
                          {failure.error}
                        </p>

                        <p>
                          <strong>Related Tests:</strong>
                        </p>

                        {(failure.tests || []).map((test, index) => (
                          <p
                            key={`${test.run_id}-${test.test_id}-${index}`}
                          >
                            {test.run_id} - {test.test_name}
                          </p>
                        ))}
                      </div>
                    ))
                  )}
                </div>

             
                {/* Retry Candidates */}
                <div
                  className="analytics-card"
                  hidden={activeSubMenu !== "failure-analytics"}
                >
                  <h3>
                    Retry Candidates ({analytics.retry_candidates_count || 0})
                  </h3>

                  {retryCandidates.length === 0 ? (
                    <p>No retry candidates found.</p>
                  ) : (
                    <div className="table-container">
                      <table className="runs-table">
                        <thead>
                          <tr>
                            <th>Test ID</th>
                            <th>Test Name</th>
                            <th>Latest Run ID</th>
                            <th>Status</th>
                            <th>Executions</th>
                            <th>Total Retries</th>
                            <th>Duration (ms)</th>
                            <th>RTM Key</th>
                            <th>Failure Category</th>
                            <th>History</th>
                          </tr>
                        </thead>

                        <tbody>
                          {retryCandidates.map((test, index) => (
                            <tr
                              key={`${test.project}-${test.framework}-${test.test_id || test.test_name || index}`}
                            >
                              <td>{test.test_id || "Not available"}</td>

                              <td>{test.test_name || "Unnamed Test"}</td>

                              <td>{test.run_id || "Not available"}</td>

                              <td>
                                <span
                                  className={`status-badge ${String(
                                    test.status || "unknown"
                                  ).toLowerCase()}`}
                                >
                                  {test.status || "unknown"}
                                </span>
                              </td>

                              <td>{test.execution_count ?? 0}</td>

                              <td>{test.total_retry_count ?? 0}</td>

                              <td>{test.duration_ms ?? 0}</td>

                              <td>{test.rtm_test_case_key || "Not mapped"}</td>

                              <td>
                                {test.failure_category || "Not classified"}
                              </td>

                              <td>
                                {test.execution_history?.length ? (
                                  <details>
                                    <summary>View History</summary>

                                    <div className="execution-history">
                                      {test.execution_history.map((item, historyIndex) => (
                                        <div
                                          className="execution-history-item"
                                          key={`${item.run_id}-${historyIndex}`}
                                        >
                                          <p>
                                            <strong>Run:</strong>{" "}
                                            {item.run_id || "Not available"}
                                          </p>

                                          <p>
                                            <strong>Status:</strong>{" "}
                                            {item.status || "unknown"}
                                          </p>

                                          <p>
                                            <strong>Retries:</strong>{" "}
                                            {item.retry_count ?? 0}
                                          </p>

                                          <p>
                                            <strong>Duration:</strong>{" "}
                                            {item.duration_ms ?? 0} ms
                                          </p>

                                          <p>
                                            <strong>Date:</strong>{" "}
                                            {item.created_at || "Not available"}
                                          </p>
                                        </div>
                                      ))}
                                    </div>
                                  </details>
                                ) : (
                                  "No history"
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>

              </>
            )}
          </section>

          
        
          {/* Recent Test Runs Filters */}
          <section
            className="filter-section"
            hidden={activeSubMenu !== "recent-runs"}
          >
            <div className="filter-group">
              <label htmlFor="runSearch">Search Test Runs</label>
              <input
                id="runSearch"
                type="text"
                placeholder="Search Project Name or Run ID..."
                value={runSearch}
                onChange={(event) => setRunSearch(event.target.value)}
              />
            </div>

            <div className="filter-group">
              <label htmlFor="frameworkFilter">Framework</label>
              <select
                id="frameworkFilter"
                value={frameworkFilter}
                onChange={(event) => setFrameworkFilter(event.target.value)}
              >
                <option value="all">All Frameworks</option>
                <option value="playwright">Playwright</option>
                <option value="selenium">Selenium</option>
                <option value="api">API</option>
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="statusFilter">Test Status</label>
              <select
                id="statusFilter"
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}
              >
                <option value="all">All Statuses</option>
                <option value="passed">Passed</option>
                <option value="failed">Failed</option>
                <option value="skipped">Skipped</option>
                <option value="flaky">Flaky</option>
                <option value="timed_out">Timed Out</option>
                <option value="error">Error</option>
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="sortBy">Sort By</label>
              <select
                id="sortBy"
                value={sortBy}
                onChange={(event) => setSortBy(event.target.value)}
              >
                <option value="newest">Newest First</option>
                <option value="oldest">Oldest First</option>
                <option value="failed">Most Failed</option>
                <option value="passed">Most Passed</option>
                <option value="total">Most Tests</option>
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="pageSize">Records Per Page</label>
              <select
                id="pageSize"
                value={pageSize}
                onChange={(event) => setPageSize(Number(event.target.value))}
              >
                <option value={10}>10</option>
                <option value={25}>25</option>
                <option value={50}>50</option>
              </select>
            </div>

            <div className="filter-group">
              <label>Actions</label>
              <button
                type="button"
                className="view-button"
                onClick={resetRunFilters}
              >
                Reset Filters
              </button>
            </div>
          </section>



          {/* Flaky Test Filters */}
          <section
              className="filter-section flaky-filter-section"
              hidden={
                ![
                  "flaky-tests",
                  "flaky-trends",
                  "root-cause-correlation",
                  "root-cause-analysis"
                ].includes(activeSubMenu)
              }
            >

            <div className="filter-group">
              <label htmlFor="flakyProjectFilter">
                Project
              </label>

              <select
                id="flakyProjectFilter"
                value={rootCauseProjectFilter}
                onChange={(event) =>
                  setRootCauseProjectFilter(event.target.value)
                }
              >
                <option value="all">All Projects</option>

                {flakyProjects.map((project) => (
                  <option key={project} value={project}>
                    {project}
                  </option>
                ))}
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="flakyFrameworkFilter">
                Framework
              </label>

              <select
                id="flakyFrameworkFilter"
                value={rootCauseFrameworkFilter}
                onChange={(event) =>
                  setRootCauseFrameworkFilter(event.target.value)
                }
              >
                <option value="all">All Frameworks</option>

                {flakyFrameworks.map((framework) => (
                  <option key={framework} value={framework}>
                    {framework.toUpperCase()}
                  </option>
                ))}
              </select>
            </div>

          </section>

          {/* Flaky Test Intelligence */}
         <section className="flaky-section" hidden={activeSubMenu !== "flaky-tests"}>
            <div className="section-heading">
              <div>
                <h2>Flaky Test Intelligence</h2>
                <p>
                  Tests showing inconsistent pass and fail results across runs.
                </p>
              </div>

              {flakySummary && (
                <span className="flaky-count">
                  {flakySummary.flaky_tests_count} Flaky Tests
                </span>
              )}
            </div>

            {flakyTestsLoading ? (
              <p>Loading flaky test intelligence...</p>
            ) : flakyTestsError ? (
              <p className="error-message">{flakyTestsError}</p>
            ) : flakyTests.length === 0 ? (
              <div className="flaky-empty">
                <h3>No Flaky Tests Detected</h3>
                <p>
                  No tests currently meet the minimum execution and
                  inconsistent outcome criteria.
                </p>
                <small>
                  Test groups analyzed:{" "}
                  {flakySummary?.total_test_groups_analyzed ?? 0}
                </small>
              </div>
            ) : (
              <>
                <div className="flaky-summary-grid">
                  <div className="flaky-summary-card">
                    <span>Flaky Tests</span>
                    <strong>
                      {flakySummary?.flaky_tests_count ?? 0}
                    </strong>
                  </div>

                  <div className="flaky-summary-card">
                    <span>Test Groups Analyzed</span>
                    <strong>
                      {flakySummary?.total_test_groups_analyzed ?? 0}
                    </strong>
                  </div>

                  <div className="flaky-summary-card">
                    <span>Minimum Executions</span>
                    <strong>
                      {flakySummary?.minimum_executions_required ?? 2}
                    </strong>
                  </div>
                </div>

                <div className="flaky-test-list">
                  {flakyTests.map((test) => (
                    <div
                      className="flaky-test-card"
                      key={`${test.project}-${test.framework}-${test.test_id}`}
                    >
                      <div className="flaky-test-header">
                        <div>
                          <h3>{test.test_name}</h3>
                          <p>
                            {test.project} Â· {test.framework} Â· {test.test_id}
                          </p>
                        </div>

                        <div className="flaky-score">
                          <strong>
                            {test.flakiness_percentage}%
                          </strong>
                          <span>Flakiness Score</span>
                        </div>
                      </div>

                      <div className="flaky-metrics">
                        <div>
                          <span>Total Executions</span>
                          <strong>{test.total_executions}</strong>
                        </div>

                        <div>
                          <span>Passed</span>
                          <strong className="passed-text">
                            {test.passed}
                          </strong>
                        </div>

                        <div>
                          <span>Failed</span>
                          <strong className="failed-text">
                            {test.failed}
                          </strong>
                        </div>

                        <div>
                          <span>Total Retries</span>
                          <strong>{test.total_retries}</strong>
                        </div>
                      </div>

                      <div className="flaky-progress-track">
                        <div
                          className="flaky-progress-fill"
                          style={{
                            width: `${Math.min(
                              100,
                              Math.max(0, Number(test.flakiness_percentage) || 0)
                            )}%`
                          }}
                        />
                      </div>

                      <div className="flaky-recommendation">
                        <strong>Recommendation:</strong>{" "}
                        {test.recommendation}
                      </div>

                      <div className="flaky-history">
                        <h4>Execution History</h4>

                        <div className="flaky-history-table">
                          <div className="flaky-history-row flaky-history-heading">
                            <span>Run ID</span>
                            <span>Status</span>
                            <span>Retries</span>
                            <span>Execution Time</span>
                          </div>

                          {test.history?.map((item, index) => (
                            <div
                              className="flaky-history-row"
                              key={`${item.run_id}-${index}`}
                            >
                              <span>{item.run_id}</span>

                              <span
                                className={`history-status ${item.status}`}
                              >
                                {item.status}
                              </span>

                              <span>{item.retry_count}</span>
                              <span>{item.created_at}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </>
            )}
          </section>

          {/* Flaky Test Trend Analysis */}
          <section className="flaky-trend-section" hidden={activeSubMenu !== "flaky-trends"}>
            <div className="section-heading">
              <div>
                <h2>Flaky Test Trend Analysis</h2>
                <p>
                  Track how test stability changes across successive executions.
                </p>
              </div>
            </div>

            {flakyTrendsLoading ? (
              <p>Loading flaky test trends...</p>
            ) : flakyTrendsError ? (
              <p className="error-message">{flakyTrendsError}</p>
            ) : flakyTrends.length === 0 ? (
              <div className="flaky-empty">
                <h3>No Flaky Test Trends Available</h3>
                <p>
                  Trend information will appear when test execution
                  history is available.
                </p>
              </div>
            ) : (
              <div className="trend-test-list">
                {flakyTrends.map((test) => {
                  const points = Array.isArray(test.trend_points)
                    ? test.trend_points
                    : [];

                  const latestScore =
                    test.latest_flakiness_percentage;

                  return (
                    <div
                      className="trend-test-card"
                      key={`${test.project}-${test.framework}-${test.test_id}`}
                    >
                      <div className="trend-test-header">
                        <div>
                          <h3>{test.test_name}</h3>
                          <p>
                            {test.project} Â· {test.framework} Â· {test.test_id}
                          </p>
                        </div>

                        <div className="trend-latest-score">
                          <strong>
                            {latestScore === null ||
                              latestScore === undefined
                              ? "N/A"
                              : `${latestScore}%`}
                          </strong>
                          <span>Latest Flakiness</span>
                        </div>
                      </div>

                      <div className="trend-summary-grid">
                        <div>
                          <span>Total Executions</span>
                          <strong>{test.total_executions ?? 0}</strong>
                        </div>

                        <div>
                          <span>Passed</span>
                          <strong className="passed-text">
                            {test.passed ?? 0}
                          </strong>
                        </div>

                        <div>
                          <span>Failed</span>
                          <strong className="failed-text">
                            {test.failed ?? 0}
                          </strong>
                        </div>

                        <div>
                          <span>Overall Trend</span>
                          <strong
                            className={`trend-direction ${getTrendClass(
                              test.overall_trend
                            )}`}
                          >
                            {getTrendLabel(test.overall_trend)}
                          </strong>
                        </div>
                      </div>

                      <div className="trend-chart">
                        <h4>Flakiness by Execution</h4>

                        <div className="trend-chart-bars">
                          {points.map((point, index) => {
                            const score = point.flakiness_percentage;
                            const hasScore = score !== null && score !== undefined;
                            const value = hasScore
                              ? Math.min(100, Math.max(0, Number(score) || 0))
                              : 0;

                            return (
                              <div
                                className="trend-chart-column"
                                key={`chart-${point.run_id}-${index}`}
                              >
                                <strong>
                                  {hasScore ? `${score}%` : "N/A"}
                                </strong>

                                <div className="trend-chart-bar-track">
                                  <div
                                    className={`trend-chart-bar ${point.status}`}
                                    style={{
                                      height: `${value}%`
                                    }}
                                  />
                                </div>

                                <span>{point.run_id}</span>
                                <small>{point.status}</small>
                              </div>
                            );
                          })}
                        </div>

                        <p className="trend-chart-note">
                          Lower flakiness indicates better test stability.
                        </p>
                      </div>

                      <div className="trend-timeline">
                        <h4>Execution Trend</h4>

                        {points.length === 0 ? (
                          <p>No execution trend points available.</p>
                        ) : (
                          points.map((point, index) => {
                            const score = point.flakiness_percentage;
                            const hasScore =
                              score !== null && score !== undefined;

                            const safeScore = hasScore
                              ? Math.min(
                                100,
                                Math.max(0, Number(score) || 0)
                              )
                              : 0;

                            return (
                              <div
                                className="trend-point"
                                key={`${point.run_id}-${index}`}
                              >
                                <div className="trend-point-header">
                                  <div>
                                    <strong>{point.run_id}</strong>
                                    <span>{point.created_at}</span>
                                  </div>

                                  <div className="trend-point-meta">
                                    <span
                                      className={`history-status ${point.status}`}
                                    >
                                      {point.status}
                                    </span>

                                    <strong>
                                      {hasScore ? `${score}%` : "N/A"}
                                    </strong>
                                  </div>
                                </div>

                                <div className="trend-score-track">
                                  <div
                                    className="trend-score-fill"
                                    style={{
                                      width: `${safeScore}%`
                                    }}
                                  />
                                </div>

                                <div className="trend-point-footer">
                                  <span>
                                    Executions: {point.total_executions ?? 0}
                                  </span>

                                  <span>
                                    Passed: {point.passed ?? 0}
                                  </span>

                                  <span>
                                    Failed: {point.failed ?? 0}
                                  </span>

                                  <span
                                    className={`trend-direction ${getTrendClass(
                                      point.trend_direction
                                    )}`}
                                  >
                                    {getTrendLabel(point.trend_direction)}
                                  </span>
                                </div>
                              </div>
                            );
                          })
                        )}
                      </div>

                      <div className="trend-interpretation">
                      <strong>Trend Interpretation:</strong>{" "}
                      {test.overall_trend === "improving"
                        ? "Recent executions indicate improving stability. Continue monitoring before confirming the test is stable."
                        : test.overall_trend === "worsening"
                          ? "The test is showing declining stability. Further investigation is recommended."
                          : test.overall_trend === "stable"
                            ? "The test stability has remained relatively consistent across executions."
                            : test.overall_trend === "baseline"
                              ? "Baseline established. No previous execution is available for comparison."
                              : "Insufficient execution history to identify a reliable stability trend."}
                    </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

            
{/* Flaky Test Root Cause Correlation */}
<section className="correlation-section"  hidden={activeSubMenu !== "root-cause-correlation"}>
  <div className="section-header">
    <div>
      <h2>Flaky Test Root Cause</h2>
      <p>
        Identify unstable tests and understand their probable failure reasons.
      </p>
    </div>
  </div>

  {correlationLoading ? (
    <p>Loading flaky test root cause...</p>
  ) : correlationError ? (
    <p className="error-message">{correlationError}</p>
  ) : !correlationData ||
    !Array.isArray(correlationData.flaky_tests) ||
    correlationData.flaky_tests.length === 0 ? (
    <p>No flaky tests found for the selected filters.</p>
  ) : (
    <>
      <div className="correlation-summary">
        <span>
          Total Flaky Tests:{" "}
          <strong>{correlationData.total_flaky_tests ?? 0}</strong>
        </span>

        <span>
          Correlated Tests:{" "}
          <strong>{correlationData.correlated_tests_count ?? 0}</strong>
        </span>
      </div>

      <div className="correlation-list">
        {correlationData.flaky_tests.map((test, index) => {
          const failure = test.failure_details?.[0];

          return (
            <div
              className="correlation-card"
              key={`${test.project}-${test.framework}-${test.test_id}-${index}`}
            >
              <h3>{test.test_name || test.test_id}</h3>

              <p>
                <strong>Test ID:</strong> {test.test_id}
              </p>

              <p>
                <strong>Project:</strong> {test.project}
                {" | "}
                <strong>Framework:</strong> {test.framework}
              </p>

              <p>
                <strong>Flakiness:</strong>{" "}
                {test.flakiness_percentage ?? 0}%
                {" | "}
                <strong>Executions:</strong>{" "}
                {test.total_executions ?? 0}
              </p>

              {failure ? (
                <>
                  <p>
                    <strong>Probable Cause:</strong>{" "}
                    {failure.probable_cause || "Not identified"}
                  </p>

                  <p>
                    <strong>Recommended Action:</strong>{" "}
                    {failure.recommendation || "Further investigation required."}
                  </p>
                </>
              ) : (
                <p>No matching failure details available.</p>
              )}
            </div>
          );
        })}
      </div>
    </>
  )}
</section>

          {/* Root Cause Intelligence */}
          <section className="root-cause-section" hidden={activeSubMenu !== "root-cause-analysis"}>
            <div className="section-header">
              <div>
                <h2>Test Failure Root Cause Intelligence</h2>
                <p>
                  Identify recurring failure patterns, probable causes
                  and recommended corrective actions.
                </p>
              </div>
            </div>

            {rootCauseLoading ? (
              <p>Loading root cause intelligence...</p>
            ) : rootCauseError ? (
              <p className="error-message">{rootCauseError}</p>
            ) : !rootCauseData ? (
              <p>No root cause data available.</p>
            ) : (
              <>
                <div className="root-cause-summary">
                  <div className="summary-card">
                    <h3>Total Failures Analyzed</h3>
                    <strong>
                      {rootCauseData.total_failures_analyzed ?? 0}
                    </strong>
                  </div>

                  <div className="summary-card">
                    <h3>Root Cause Groups</h3>
                    <strong>
                      {rootCauseData.analyzed_failure_groups ?? 0}
                    </strong>
                  </div>

                  <div className="summary-card">
                    <h3>Incomplete Failures</h3>
                    <strong>
                      {rootCauseData.incomplete_failures ?? 0}
                    </strong>
                  </div>

                  <div className="summary-card">
                    <h3>High Severity Groups</h3>
                    <strong>
                      {rootCauseData.high_severity_groups ?? 0}
                    </strong>
                  </div>
                </div>

                <div className="root-cause-categories">
                  <h3>Failure Category Distribution</h3>

                  {Object.entries(
                    rootCauseData.category_distribution || {}
                  ).length === 0 ? (
                    <p>No categorized failures available.</p>
                  ) : (
                    Object.entries(
                      rootCauseData.category_distribution || {}
                    ).map(([category, count]) => (
                      <div
                        className="root-cause-category"
                        key={category}
                      >
                        <span>{category}</span>
                        <strong>{count}</strong>
                      </div>
                    ))
                  )}
                </div>

                <div className="root-cause-groups">
                  
                      <h3>Root Cause Analysis</h3>

                      {!rootCauseData.root_cause_groups?.length ? (
                        <p>No failure patterns identified.</p>
                      ) : (
                        rootCauseData.root_cause_groups.map((group) => (
                          <div
                            className="root-cause-card"
                            key={group.fingerprint}
                          >
                            <div className="root-cause-card-header">
                              <div>
                                <h4>
                                  {group.failure_category} -{" "}
                                  {group.occurrence_count} Occurrences
                                </h4>

                                <p>
                                  Framework:{" "}
                                  {group.frameworks?.join(", ") || "Unknown"}
                                </p>
                              </div>

                              <span className={`severity-badge ${group.severity}`}>
                                {group.severity}
                              </span>
                            </div>

                            {/* Root Cause Metrics */}
                            <div className="root-cause-metrics">
                              <span>
                                Confidence:{" "}
                                {(Number(group.confidence) * 100 || 0).toFixed(0)}%
                              </span>

                              <span>
                                Projects: {group.projects?.length || 0}
                              </span>

                              <span>
                                Affected Tests:{" "}
                                {group.affected_test_count ??
                                  group.affected_tests?.length ??
                                  0}
                              </span>

                              <span>
                                Occurrences: {group.occurrence_count || 0}
                              </span>
                            </div>

                            {/* Recurrence Status */}
                            <div className="root-cause-detail">
                              <strong>Recurrence Status</strong>

                              <p>
                                {group.recurring
                                  ? "Recurring - This failure pattern has appeared multiple times."
                                  : "Not recurring yet - Only one occurrence detected."}
                              </p>
                            </div>

                            {/* Timeline */}
                            <div className="root-cause-timeline">
                              <div>
                                <strong>First Seen</strong>
                                <p>{group.first_seen || "Not available"}</p>
                              </div>

                              <div>
                                <strong>Last Seen</strong>
                                <p>{group.last_seen || "Not available"}</p>
                              </div>
                            </div>

                            {/* Probable Cause */}
                            <div className="root-cause-detail">
                              <strong>Probable Cause</strong>
                              <p>{group.probable_cause || "Not available"}</p>
                            </div>

                            {/* Recommended Action */}
                            <div className="root-cause-detail">
                              <strong>Recommended Action</strong>
                              <p>{group.recommendation || "Not available"}</p>
                            </div>

                            <button
                              type="button"
                              className="root-cause-expand-button"
                              onClick={() =>
                                setExpandedRootCause(
                                  expandedRootCause === group.fingerprint
                                    ? null
                                    : group.fingerprint
                                )
                              }
                            >
                              {expandedRootCause === group.fingerprint
                                ? "Hide Details"
                                : "View Root Cause Details"}
                            </button>

                            {expandedRootCause === group.fingerprint && (
                              <div className="root-cause-expanded">

                                {/* Detailed Root Cause */}
                                <div>
                                  <strong>Detailed Root Cause</strong>
                                  <p>{group.root_cause || "Not available"}</p>
                                </div>

                                {/* Normalized Error */}
                                <div>
                                  <strong>Normalized Error</strong>
                                  <p className="root-cause-error">
                                    {group.normalized_error || "Not available"}
                                  </p>
                                </div>

                                {/* Framework Insight */}
                                <div>
                                  <strong>Framework Insight</strong>
                                  <p>
                                    {group.framework_insight || "Not available"}
                                  </p>
                                </div>

                                {/* Framework-wise Occurrence Breakdown */}
                                <div className="root-cause-detail">
                                  <strong>Framework-wise Occurrences</strong>

                                  {Object.entries(
                                    (group.runs || []).reduce((counts, run) => {
                                      const framework = (run.framework || "Unknown").trim();

                                      const displayName = {
                                        api: "API",
                                        playwright: "Playwright",
                                        selenium: "Selenium"
                                      }[framework.toLowerCase()] || framework;

                                      counts[displayName] = (counts[displayName] || 0) + 1;

                                      return counts;
                                    }, {})
                                  ).length === 0 ? (
                                    <p>No framework occurrence data available.</p>
                                  ) : (
                                    Object.entries(
                                      (group.runs || []).reduce((counts, run) => {
                                        const framework = (run.framework || "Unknown").trim();

                                        const displayName = {
                                          api: "API",
                                          playwright: "Playwright",
                                          selenium: "Selenium"
                                        }[framework.toLowerCase()] || framework;

                                        counts[displayName] = (counts[displayName] || 0) + 1;

                                        return counts;
                                      }, {})
                                    ).map(([framework, count]) => (
                                      <div className="root-cause-run" key={framework}>
                                        <strong>{framework}</strong>
                                        <span>{count} Occurrences</span>
                                      </div>
                                    ))
                                  )}
                                </div>

                                {/* Project-wise Recurrence */}
                                <div>
                                  <strong>Project-wise Recurrence</strong>

                                  {Object.entries(
                                    group.recurrence_by_project || {}
                                  ).length === 0 ? (
                                    <p>No project recurrence data available.</p>
                                  ) : (
                                    Object.entries(
                                      group.recurrence_by_project
                                    ).map(([projectName, count]) => (
                                      <div
                                        className="root-cause-run"
                                        key={projectName}
                                      >
                                        <strong>{projectName}</strong>
                                        <span>{count} Occurrences</span>
                                      </div>
                                    ))
                                  )}
                                </div>

                                {/* Affected Tests */}
                                <div>
                                  <strong>Affected Tests</strong>

                                  {(group.affected_tests || []).length === 0 ? (
                                    <p>No affected test details available.</p>
                                  ) : (
                                    group.affected_tests.map((test, index) => (
                                      <div
                                        className="root-cause-run"
                                        key={`${test.project}-${test.test_id}-${index}`}
                                      >
                                        <strong>
                                          {test.test_id || "No Test ID"}
                                        </strong>
                                        <span>
                                          {test.test_name || "Unnamed Test"}
                                        </span>
                                        <span>
                                          Project: {test.project || "Unknown"}
                                        </span>
                                        <span>
                                          Occurrences: {test.occurrence_count ?? "N/A"}
                                        </span>
                                        <span>
                                          Frameworks: {(test.frameworks || []).join(", ") || "Unknown"}
                                        </span>
                                      </div>
                                    ))
                                  )}
                                </div>

                                {/* Debugging Steps */}
                                <div>
                                  <strong>Debugging Steps</strong>

                                  <ol>
                                    {(group.debugging_steps || []).map(
                                      (step, index) => (
                                        <li key={index}>{step}</li>
                                      )
                                    )}
                                  </ol>
                                </div>

                                {/* Original Error Evidence */}
                                <div>
                                  <strong>Original Error Evidence</strong>

                                  {(group.error_examples || []).length === 0 ? (
                                    <p>No original error examples available.</p>
                                  ) : (
                                    group.error_examples.map((example, index) => (
                                      <div
                                        className="root-cause-evidence"
                                        key={`${example.run_id}-${index}`}
                                      >
                                        <p>
                                          <strong>Test:</strong>{" "}
                                          {example.test_name || example.test_id || "Unknown"}
                                        </p>

                                        <p>
                                          <strong>Run ID:</strong>{" "}
                                          {example.run_id || "Unknown"}
                                        </p>

                                        <p>
                                          <strong>Status:</strong>{" "}
                                          {example.status || "Unknown"}
                                        </p>

                                        <p>
                                          <strong>Error Message:</strong>
                                        </p>

                                        <pre>
                                          {example.error_message || "No error message stored"}
                                        </pre>

                                        {example.stack_trace && (
                                          <details>
                                            <summary>View Stack Trace</summary>
                                            <pre>{example.stack_trace}</pre>
                                          </details>
                                        )}
                                      </div>
                                    ))
                                  )}
                                </div>

                                {/* Affected Test Runs */}
                                <div>
                                  <strong>Affected Test Runs</strong>

                                  {(group.runs || []).map((run, index) => (
                                    <div
                                      className="root-cause-run"
                                      key={`${run.run_id}-${index}`}
                                    >
                                      <strong>{run.run_id}</strong>
                                      <span>{run.project}</span>
                                      <span>{run.status}</span>
                                      <small>{run.created_at}</small>
                                    </div>
                                  ))}
                                </div>

                                {/* Failure Fingerprint */}
                                <div>
                                  <strong>Failure Fingerprint</strong>
                                  <p className="root-cause-fingerprint">
                                    {group.fingerprint}
                                  </p>
                                </div>

                              </div>
                            )}
                          </div>
                        ))
                      )}
                    </div>


                <p className="root-cause-note">
                  Note: Root causes are rule-based hypotheses derived
                  from available failure evidence, not confirmed diagnoses.
                </p>
              </>
            )}
          </section>


          {/* Recent Test Runs */}
          <section className="runs-section" hidden={activeSubMenu !== "recent-runs"}>

            <h2>Recent Test Runs</h2>
            
            {filteredRuns.length === 0 ? (
              <p>
               No test runs found for the selected filters or search.
              </p>
            ) : (
              <div className="table-container">
                <table className="runs-table">

                  <thead>
                    <tr>
                      <th>Project</th>
                      <th>Run ID</th>
                      <th>Framework</th>
                      <th>Total Tests</th>
                      <th>Passed</th>
                      <th>Failed</th>
                      <th>Error</th>
                      <th>Timed Out</th>
                      <th>Skipped</th>
                      <th>Flaky</th>
                      <th>Unknown</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                   
                  <tbody>
                    {paginatedRuns.map((run, index) => {
                      const totalTests = getNumber(
                        run.total_tests,
                        run.total
                      );

                      const passed = getNumber(
                        run.passed,
                        run.passed_tests
                      );

                      const failed = getNumber(
                        run.failed,
                        run.failed_tests
                      );

                      const skipped = getNumber(
                        run.skipped,
                        run.skipped_tests
                      );

                      const errorCount = getNumber(
                        run.error,
                        run.error_tests
                      );

                      const timedOut = getNumber(
                        run.timed_out,
                        run.timed_out_tests
                      );

                      const flaky = getNumber(
                        run.flaky,
                        run.flaky_tests
                      );

                      const unknown = getNumber(
                        run.unknown,
                        run.unknown_tests
                      );

                      const failedOnly = getNumber(
                        run.failed_only,
                        Math.max(0, failed - errorCount - timedOut)
                      );

                      const runStatus =
                        failedOnly > 0
                          ? "Failed"
                          : errorCount > 0
                            ? "Error"
                            : timedOut > 0
                              ? "Timed Out"
                              : flaky > 0
                                ? "Flaky"
                                : totalTests > 0 && passed + skipped >= totalTests
                                  ? "Passed"
                                  : "In Progress / Unknown";

                      return (
                        <tr
                          key={`${getProject(run)}-${getRunId(run)}-${index}`}
                        >
                          <td>{getProject(run)}</td>
                          <td>{getRunId(run)}</td>
                          <td>{formatFramework(run.framework ?? "unknown")}</td>
                          <td>{totalTests}</td>
                          <td>{passed}</td>
                          <td>{failedOnly}</td>
                          <td>{errorCount}</td>
                          <td>{timedOut}</td>
                          <td>{skipped}</td>
                          <td>{flaky}</td>
                          <td>{unknown}</td>
                          <td>{runStatus}</td>
                          <td>
                            <button
                              className="view-button"
                              onClick={() => viewTestDetails(run)}
                            >
                              View Tests
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>

                </table>
                <div className="pagination-container">
                  <p>
                    Showing <strong>{startRecord}-{endRecord}</strong> of{" "}
                    <strong>{totalRuns}</strong> test runs
                  </p>

                  <div className="pagination-buttons">
                    <button
                      type="button"
                      disabled={currentPage === 1}
                      onClick={() => setCurrentPage((page) => page - 1)}
                    >
                      Previous
                    </button>

                    <span>
                      Page {currentPage} of {totalPages}
                    </span>

                    <button
                      type="button"
                      disabled={currentPage >= totalPages}
                      onClick={() => setCurrentPage((page) => page + 1)}
                    >
                      Next
                    </button>
                  </div>
                </div>
              </div>
            )}

          </section>

          {/* Test Details */}
         {activeSubMenu === "test-details" && !selectedRun && (
              <p>
                Select a test run from Recent Test Runs to view its details.
              </p>
            )}

            {activeSubMenu === "test-details" && selectedRun && (
              <section className="test-details-section">

              <h2>Test Results</h2>
              <p>
                <strong>Run Timestamp:</strong>{" "}
                {selectedRun.created_at
                  ? new Date(selectedRun.created_at).toLocaleString()
                  : "Not available"}
              </p>
              <p>
                <strong>Project:</strong>{" "}
                {getProject(selectedRun)}
              </p>

              <p>
                <strong>Run ID:</strong>{" "}
                {getRunId(selectedRun)}
              </p>

              <p>
                <strong>Framework:</strong>{" "}
                {formatFramework(selectedRun.framework)}
              </p>

              {detailsLoading && (
                <p>Loading test results...</p>
              )}

              {detailsError && (
                <div className="error-message">
                  {detailsError}
                </div>
              )}

              {!detailsLoading && !detailsError && (
                <>

                  <div className="failure-summary">
                    <div>
                      <strong>Failure Analysis</strong>

                      <p>
                        {failureCount} failed, error, timed-out, or flaky
                        test(s) in this run.
                      </p>
                    </div>
                  </div>

                  {filteredTestDetails.length === 0 ? (
                    <p>No tests match the selected status.</p>
                  ) : (
                    <div className="table-container">
                      <table className="tests-table">

                        <thead>
  <tr>
    <th>Test ID</th>
    <th>Test Name</th>
    <th>RTM Test Case Key</th>
    <th>Status</th>
    <th>Duration (ms)</th>
    <th>Retry Count</th>
    <th>Analysis</th>
  </tr>
</thead>

                        <tbody>
                          {filteredTestDetails.map((test, index) => {
                            const testId =
                              test.test_id ??
                              test.id ??
                              `${test.name}-${index}`;

                            const isFailure = isFailureStatus(
                              test.status
                            );

                            const currentTestId = test.test_id ?? test.id;

                            const backendAnalysis = isFailure
                              ? runAnalyses.find(
                                  (item) =>
                                    String(item.test_id) === String(currentTestId)
                                )
                              : null;

                            const analysis = isFailure
                              ? buildFailureAnalysis(
                                test,
                                backendAnalysis
                              )
                              : null;

                            return (
                              <React.Fragment key={testId}>

                                <tr>
                                  <td>
                                    {test.test_id ?? test.id ?? "Not available"}
                                  </td>

                                  <td>
                                    {test.test_name ??
                                      test.name ??
                                      "Unnamed Test"}
                                  </td>

                                  <td>
                                    {test.rtm_test_case_key ?? "Not mapped"}
                                  </td>

                                  <td>
                                    <span
                                      className={`status-badge ${String(
                                        test.status ?? "unknown"
                                      ).toLowerCase()}`}
                                    >
                                      {test.status ?? "unknown"}
                                    </span>
                                  </td>

                                  <td>
                                    {test.duration_ms ?? 0}
                                  </td>

                                  <td>
                                    {String(test.retry_count ?? 0)}
                                  </td>

                                  <td>
                                    {isFailure ? (
                                      <button
                                        className="failure-toggle"
                                        onClick={() =>
                                          toggleFailureDetails(testId)
                                        }
                                      >
                                        {expandedFailure === testId
                                          ? "Hide Analysis"
                                          : "View Analysis"}
                                      </button>
                                    ) : (
                                      "-"
                                    )}
                                  </td>
                                </tr>

                                {expandedFailure === testId &&
                                  isFailure && (
                                    <tr>
                                      <td colSpan={7} className="failure-details-cell">
                                        <div className="failure-analysis">

                                          <h3>Failure Details</h3>

                                          <div className="failure-insights">

                                            <h4>
                                              Backend Failure Intelligence
                                            </h4>

                                            <p>
                                              <strong>Failure Type:</strong>{" "}
                                              {analysis.type}
                                            </p>

                                            <p>
                                              <strong>Severity:</strong>{" "}
                                              {analysis.severity}
                                            </p>

                                            <p>
                                              <strong>Root Cause:</strong>{" "}
                                              {analysis.rootCause}
                                            </p>

                                            <p>
                                              <strong>Possible Reason:</strong>{" "}
                                              {analysis.possibleReason}
                                            </p>

                                            <p>
                                              <strong>Recommended Action:</strong>{" "}
                                              {analysis.recommendation}
                                            </p>

                                            <p>
                                              <strong>Expected Value:</strong>{" "}
                                              {analysis.expectedValue}
                                            </p>

                                            <p>
                                              <strong>Actual Value:</strong>{" "}
                                              {analysis.actualValue}
                                            </p>

                                            <p>
                                              <strong>Source Location:</strong>{" "}
                                              {analysis.sourceLocation}
                                            </p>

                                            <p>
                                              <strong>Line:</strong>{" "}
                                              {analysis.lineNumber}
                                            </p>

                                            <p>
                                              <strong>Column:</strong>{" "}
                                              {analysis.columnNumber}
                                            </p>

                                            <hr />

                                            <h4>Debugging Steps</h4>

                                            {analysis.debuggingSteps.length > 0 ? (
                                              <ol>
                                                {analysis.debuggingSteps.map(
                                                  (step, stepIndex) => (
                                                    <li key={stepIndex}>
                                                      {step}
                                                    </li>
                                                  )
                                                )}
                                              </ol>
                                            ) : (
                                              <p>Not available</p>
                                            )}

                                            <p>
                                              <strong>Framework Insight:</strong>{" "}
                                              {analysis.frameworkInsight}
                                            </p>

                                            <p>
                                              <strong>Confidence:</strong>{" "}
                                              {analysis.confidence !== undefined &&
                                                analysis.confidence !== null
                                                ? `${(
                                                  Number(analysis.confidence) *
                                                  100
                                                ).toFixed(0)}%`
                                                : "Not available"}
                                            </p>

                                            <p>
                                              <strong>Analysis Type:</strong>{" "}
                                              {analysis.analysisType}
                                            </p>

                                            <p>
                                              <em>
                                                Root cause and recommendations
                                                are rule-based suggestions and
                                                should be verified against the
                                                application logs and test evidence.
                                              </em>
                                            </p>

                                          </div>

                                          <p>
                                              <strong>Reported Category:</strong>{" "}
                                              {analysis.reportedCategory}
                                            </p>

                                            <p>
                                              <strong>Intelligence Classification:</strong>{" "}
                                              {analysis.type}
                                            </p>

                                          <p>
                                            <strong>Retry Count:</strong>{" "}
                                            {String(test.retry_count ?? 0)}
                                          </p>

                                          <div className="failure-message">
                                            <strong>Error Message</strong>

                                            <pre>
                                              {cleanErrorText(
                                                test.error_message
                                              ) ||
                                                "No error message available."}
                                            </pre>
                                          </div>

                                          <div className="stack-trace">
                                            <strong>Stack Trace</strong>

                                            <pre>
                                              {cleanErrorText(
                                                test.stack_trace
                                              ) ||
                                                "No stack trace available."}
                                            </pre>
                                          </div>

                                        </div>
                                      </td>
                                    </tr>
                                  )}

                              </React.Fragment>
                            );
                          })}
                        </tbody>

                      </table>
                    </div>
                  )}

                </>
              )}

            </section>
          )}
       </main>
  </div>
)}
</div>
  );
}

export default App;


