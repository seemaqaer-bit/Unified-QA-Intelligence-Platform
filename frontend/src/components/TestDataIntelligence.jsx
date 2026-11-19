
import { useState } from "react";
import "./TestDataIntelligence.css";

const API_URL = "http://127.0.0.1:8000";

function TestDataIntelligence({ selectedProject }) {
  const [testData, setTestData] = useState(
    JSON.stringify(
      {
        name: "Seema",
        age: 15,
        email: "invalid-email",
      },
      null,
      2
    )
  );

  const [requiredFields, setRequiredFields] = useState(
    "name, age, email"
  );

  const [fieldRules, setFieldRules] = useState(
    JSON.stringify(
      {
        age: {
          type: "integer",
          min: 18,
          max: 60,
        },
        email: {
          type: "email",
        },
      },
      null,
      2
    )
  );

  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [appliedFixes, setAppliedFixes] = useState([]);

  const analyzeData = async () => {
    setLoading(true);
    setError("");
    setResult(null);
    setAppliedFixes([]);

    try {
      const parsedTestData = JSON.parse(testData);
      const parsedRules = JSON.parse(fieldRules);

      const payload = {
        test_data: parsedTestData,
        required_fields: requiredFields
          .split(",")
          .map((field) => field.trim())
          .filter(Boolean),
        field_rules: parsedRules,
      };

      const response = await fetch(
        `${API_URL}/api/test-data/analyze`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify(payload),
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || "Test data analysis failed."
        );
      }

      setResult(data);
    } catch (err) {
      setError(
        err instanceof SyntaxError
          ? "Invalid JSON. Please check your test data or validation rules."
          : err.message
      );
    } finally {
      setLoading(false);
    }
  };

  // Apply a single suggested correction
  const applyFix = (suggestion) => {
    if (
      !suggestion.auto_fixable ||
      suggestion.suggested_value === null
    ) {
      return;
    }

    try {
      const parsedData = JSON.parse(testData);

      parsedData[suggestion.field] =
        suggestion.suggested_value;

      setTestData(JSON.stringify(parsedData, null, 2));

      setAppliedFixes((previous) => [
        ...previous,
        suggestion.field,
      ]);
    } catch {
      setError("Unable to apply correction. Invalid JSON.");
    }
  };

  // Apply all available suggested corrections
  const applyAllFixes = () => {
    try {
      const parsedData = JSON.parse(testData);

      const suggestions = result?.fix_suggestions || [];

      const appliedFields = [];

      suggestions.forEach((suggestion) => {
        if (
          suggestion.auto_fixable &&
          suggestion.suggested_value !== null
        ) {
          parsedData[suggestion.field] =
            suggestion.suggested_value;

          appliedFields.push(suggestion.field);
        }
      });

      setTestData(JSON.stringify(parsedData, null, 2));
      setAppliedFixes(appliedFields);
      setError("");
    } catch {
      setError("Unable to apply corrections.");
    }
  };

  return (
    <section className="tdi-section">
            {selectedProject && (
            <div className="tdi-project-context">
              <strong>Selected Project:</strong>{" "}
              {selectedProject.name || selectedProject.project_name || "Project"}
              <p>
                <strong>Path:</strong> {selectedProject.root_path || "Not available"}
              </p>
            </div>
          )}
      <div className="tdi-header">
        <div>
          <h2>Test Data Intelligence</h2>
          <p>
            Detect missing fields, validate test data and
            measure data quality.
          </p>
        </div>
      </div>

      <div className="tdi-input-grid">

        <div className="tdi-card">
          <label>Test Data JSON</label>

          <textarea
            value={testData}
            onChange={(e) => setTestData(e.target.value)}
            spellCheck="false"
          />
        </div>

        <div className="tdi-card">

          <label>Required Fields</label>

          <input
            type="text"
            value={requiredFields}
            onChange={(e) =>
              setRequiredFields(e.target.value)
            }
            placeholder="name, age, email"
          />

          <label className="tdi-rules-label">
            Field Validation Rules (JSON)
          </label>

          <textarea
            value={fieldRules}
            onChange={(e) =>
              setFieldRules(e.target.value)
            }
            spellCheck="false"
          />

          <button
            className="tdi-analyze-button"
            onClick={analyzeData}
            disabled={loading}
          >
            {loading ? "Analyzing..." : "Analyze Test Data"}
          </button>

        </div>
      </div>

      {error && (
        <div className="tdi-error">
          {error}
        </div>
      )}

      {result && (
        <div className="tdi-results">

          <h3>Analysis Results</h3>

          <div className="tdi-metrics">

            <div className="tdi-metric-card">
              <span>Data Quality Score</span>
              <strong>{result.quality_score}%</strong>
            </div>

            <div className="tdi-metric-card">
              <span>Total Checks</span>
              <strong>{result.total_checks}</strong>
            </div>

            <div className="tdi-metric-card">
              <span>Passed Checks</span>
              <strong>{result.passed_checks}</strong>
            </div>

            <div className="tdi-metric-card">
              <span>Failed Checks</span>
              <strong>{result.failed_checks}</strong>
            </div>

          </div>

          <div className="tdi-result-card">
            <h4>Analysis Status</h4>

            <span
              className={`tdi-status ${
                result.analysis_status === "passed"
                  ? "tdi-status-passed"
                  : "tdi-status-failed"
              }`}
            >
              {result.analysis_status}
            </span>
          </div>

          <div className="tdi-result-card">

            <h4>Missing Fields</h4>

            {result.missing_fields.length > 0 ? (
              <ul>
                {result.missing_fields.map((field) => (
                  <li key={field}>{field}</li>
                ))}
              </ul>
            ) : (
              <p>No missing required fields.</p>
            )}

          </div>

          <div className="tdi-result-card">

            <h4>Invalid Values</h4>

            {result.invalid_values.length > 0 ? (

              <div className="tdi-table-wrapper">

                <table className="tdi-table">

                  <thead>
                    <tr>
                      <th>Field</th>
                      <th>Value</th>
                      <th>Rule</th>
                      <th>Expected</th>
                      <th>Message</th>
                    </tr>
                  </thead>

                  <tbody>
                    {result.invalid_values.map((item, index) => (
                      <tr key={`${item.field}-${item.rule}-${index}`}>
                        <td>{item.field}</td>
                        <td>{String(item.value)}</td>
                        <td>{item.rule}</td>
                        <td>
                          {Array.isArray(item.expected)
                            ? item.expected.join(", ")
                            : String(item.expected)}
                        </td>
                        <td>{item.message}</td>
                      </tr>
                    ))}
                  </tbody>

                </table>

              </div>

            ) : (
              <p>No invalid values found.</p>
            )}

          </div>

          {/* AUTO FIX SUGGESTIONS */}

          {result.fix_suggestions?.length > 0 && (

            <div className="tdi-result-card">

              <div className="tdi-fix-header">
                <div>
                  <h4>Auto Fix Suggestions</h4>
                  <p>
                    Review suggested corrections before applying.
                  </p>
                </div>

                <button
                  className="tdi-apply-all-button"
                  onClick={applyAllFixes}
                  disabled={
                    result.fix_suggestions.every(
                      (item) =>
                        !item.auto_fixable ||
                        item.suggested_value === null
                    )
                  }
                >
                  Apply All Fixes
                </button>
              </div>

              <div className="tdi-fix-list">

                {result.fix_suggestions.map((item, index) => {

                  const alreadyApplied =
                    appliedFixes.includes(item.field);

                  return (
                    <div
                      className="tdi-fix-item"
                      key={`${item.field}-${index}`}
                    >

                      <div className="tdi-fix-details">

                        <strong>{item.field}</strong>

                        <p>
                          Current Value:{" "}
                          <span className="tdi-invalid-value">
                            {String(item.current_value)}
                          </span>
                        </p>

                        <p>
                          Suggested Value:{" "}
                          <span className="tdi-suggested-value">
                            {item.suggested_value === null
                              ? "Manual correction required"
                              : String(item.suggested_value)}
                          </span>
                        </p>

                        <small>{item.reason}</small>

                      </div>

                      <button
                        className="tdi-apply-button"
                        onClick={() => applyFix(item)}
                        disabled={
                          !item.auto_fixable ||
                          item.suggested_value === null ||
                          alreadyApplied
                        }
                      >
                        {alreadyApplied
                          ? "Applied"
                          : item.auto_fixable
                            ? "Apply Fix"
                            : "Manual Fix"}
                      </button>

                    </div>
                  );
                })}

              </div>

              {appliedFixes.length > 0 && (
                <p className="tdi-fix-success">
                  {appliedFixes.length} correction(s) applied
                  to the JSON editor. Run analysis again to
                  verify the updated data.
                </p>
              )}

            </div>
          )}

          <div className="tdi-result-card">

            <h4>Recommendations</h4>

            <ul>
              {result.recommendations.map(
                (recommendation, index) => (
                  <li key={index}>{recommendation}</li>
                )
              )}
            </ul>

          </div>

        </div>
      )}

    </section>
  );
}

export default TestDataIntelligence;
