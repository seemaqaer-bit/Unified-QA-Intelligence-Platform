
import React, { useState } from "react";
import "./TestDataGenerator.css";

const API_URL = "http://127.0.0.1:8000";

const initialFields = [
  {
    name: "name",
    type: "string",
    minLength: "",
    maxLength: "",
    min: "",
    max: "",
    allowedValues: ""
  },
  {
    name: "age",
    type: "integer",
    minLength: "",
    maxLength: "",
    min: 18,
    max: 60,
    allowedValues: ""
  },
  {
    name: "email",
    type: "email",
    minLength: "",
    maxLength: "",
    min: "",
    max: "",
    allowedValues: ""
  }
];

const dataTypes = [
  "string",
  "integer",
  "number",
  "boolean",
  "email",
  "phone",
  "date"
];

function TestDataGenerator() {
  const [testType, setTestType] = useState("valid");
  const [count, setCount] = useState(5);
  const [customFields, setCustomFields] = useState(initialFields);

  const [records, setRecords] = useState([]);
  const [generatedFields, setGeneratedFields] = useState([]);
  const [generatedType, setGeneratedType] = useState("");

  const [loading, setLoading] = useState(false);
  const [validationLoading, setValidationLoading] = useState(false);

  const [error, setError] = useState("");
  const [validationError, setValidationError] = useState("");

  const [validationResult, setValidationResult] = useState(null);

  // --------------------------------------------------
  // 1. UPDATE FIELD
  // --------------------------------------------------

  const updateField = (index, property, value) => {
    setCustomFields((previousFields) =>
      previousFields.map((field, fieldIndex) =>
        fieldIndex === index
          ? { ...field, [property]: value }
          : field
      )
    );
  };

  // --------------------------------------------------
  // 2. ADD FIELD
  // --------------------------------------------------

  const addField = () => {
    setCustomFields((previousFields) => [
      ...previousFields,
      {
        name: "",
        type: "string",
        minLength: "",
        maxLength: "",
        min: "",
        max: "",
        allowedValues: ""
      }
    ]);
  };

  // --------------------------------------------------
  // 3. REMOVE FIELD
  // --------------------------------------------------

  const removeField = (index) => {
    setCustomFields((previousFields) =>
      previousFields.filter((_, fieldIndex) => fieldIndex !== index)
    );
  };

  // --------------------------------------------------
  // 4. BUILD FIELD RULES
  // --------------------------------------------------

  const buildFieldRules = () => {
    const requiredFields = [];
    const fieldRules = {};

    customFields.forEach((field) => {
      const fieldName = field.name.trim();

      const rule = {
        type: field.type
      };

      if (field.type === "integer" || field.type === "number") {
        if (field.min !== "") {
          rule.min = Number(field.min);
        }

        if (field.max !== "") {
          rule.max = Number(field.max);
        }
      }

      if (field.type === "string") {
        if (field.minLength !== "") {
          rule.min_length = Number(field.minLength);
        }

        if (field.maxLength !== "") {
          rule.max_length = Number(field.maxLength);
        }
      }

      const allowedValues = field.allowedValues
        .split(",")
        .map((value) => value.trim())
        .filter(Boolean);

      if (allowedValues.length > 0) {
        rule.allowed_values = allowedValues;
      }

      requiredFields.push(fieldName);
      fieldRules[fieldName] = rule;
    });

    return {
      requiredFields,
      fieldRules
    };
  };

  // --------------------------------------------------
  // 5. VALIDATE FIELD CONFIGURATION
  // --------------------------------------------------

  const validateFields = () => {
    if (customFields.length === 0) {
      return "Please add at least one field.";
    }

    const names = customFields.map((field) => field.name.trim());

    if (names.some((name) => !name)) {
      return "Please enter a name for every field.";
    }

    const validName = /^[a-zA-Z_][a-zA-Z0-9_]*$/;

    if (names.some((name) => !validName.test(name))) {
      return "Field names must start with a letter or underscore and contain only letters, numbers, and underscores.";
    }

    if (new Set(names).size !== names.length) {
      return "Duplicate field names are not allowed.";
    }

    for (const field of customFields) {
      if (
        (field.type === "integer" || field.type === "number") &&
        field.min !== "" &&
        field.max !== "" &&
        Number(field.min) > Number(field.max)
      ) {
        return `Minimum value cannot be greater than maximum value for '${field.name}'.`;
      }

      if (
        field.type === "string" &&
        field.minLength !== "" &&
        field.maxLength !== "" &&
        Number(field.minLength) > Number(field.maxLength)
      ) {
        return `Minimum length cannot be greater than maximum length for '${field.name}'.`;
      }

      if (
        field.type === "string" &&
        (
          (field.minLength !== "" && Number(field.minLength) < 0) ||
          (field.maxLength !== "" && Number(field.maxLength) < 0)
        )
      ) {
        return `String lengths cannot be negative for '${field.name}'.`;
      }

      if (
        (field.type === "integer" || field.type === "number") &&
        (
          (field.min !== "" && !Number.isFinite(Number(field.min))) ||
          (field.max !== "" && !Number.isFinite(Number(field.max)))
        )
      ) {
        return `Please enter valid numeric limits for '${field.name}'.`;
      }
    }

    return "";
  };

  // --------------------------------------------------
  // 6. GENERATE TEST DATA
  // --------------------------------------------------

  const generateData = async () => {
    const validationErrorMessage = validateFields();

    if (validationErrorMessage) {
      setError(validationErrorMessage);
      return;
    }

    if (
      count === "" ||
      !Number.isInteger(Number(count)) ||
      Number(count) < 1 ||
      Number(count) > 100
    ) {
      setError("Number of records must be between 1 and 100.");
      return;
    }

    const { requiredFields, fieldRules } = buildFieldRules();

    setLoading(true);
    setError("");
    setRecords([]);
    setValidationResult(null);
    setValidationError("");

    try {
      const response = await fetch(
        `${API_URL}/api/test-data/generate`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({
            test_type: testType,
            count: Number(count),
            required_fields: requiredFields,
            field_rules: fieldRules
          })
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || "Unable to generate test data."
        );
      }

      setRecords(data.records || []);
      setGeneratedFields(data.fields || []);
      setGeneratedType(data.test_type || testType);

    } catch (err) {
      setError(
        err.message || "Unable to connect to backend."
      );
    } finally {
      setLoading(false);
    }
  };

  // --------------------------------------------------
  // 7. VALIDATE GENERATED TEST DATA
  // --------------------------------------------------

  const validateGeneratedData = async () => {
    if (records.length === 0) {
      setValidationError("Please generate test data first.");
      return;
    }

    const validationErrorMessage = validateFields();

    if (validationErrorMessage) {
      setValidationError(validationErrorMessage);
      return;
    }

    const { requiredFields, fieldRules } = buildFieldRules();

    setValidationLoading(true);
    setValidationError("");
    setValidationResult(null);

    try {
      const response = await fetch(
        `${API_URL}/api/test-data/validate`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({
            records: records,
            required_fields: requiredFields,
            field_rules: fieldRules
          })
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || "Unable to validate test data."
        );
      }

      setValidationResult(data);

    } catch (err) {
      setValidationError(
        err.message || "Unable to connect to validation API."
      );
    } finally {
      setValidationLoading(false);
    }
  };

  // --------------------------------------------------
  // 8. DOWNLOAD JSON
  // --------------------------------------------------

  const downloadJSON = () => {
    if (records.length === 0) return;

    const exportData = {
      test_type: generatedType,
      total_records: records.length,
      fields: generatedFields,
      records
    };

    const blob = new Blob(
      [JSON.stringify(exportData, null, 2)],
      {
        type: "application/json"
      }
    );

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = `test-data-${generatedType}.json`;

    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);

    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  // --------------------------------------------------
  // 9. DOWNLOAD CSV
  // --------------------------------------------------

  const downloadCSV = () => {
    if (records.length === 0) return;

    const escapeCSV = (value) => {
      const text = String(value ?? "");

      return `"${text.replace(/"/g, '""')}"`;
    };

    const header = generatedFields
      .map(escapeCSV)
      .join(",");

    const rows = records.map((record) =>
      generatedFields
        .map((field) => escapeCSV(record[field]))
        .join(",")
    );

    const csvContent = [
      header,
      ...rows
    ].join("\r\n");

    const blob = new Blob(
      ["\uFEFF" + csvContent],
      {
        type: "text/csv;charset=utf-8;"
      }
    );

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = `test-data-${generatedType}.csv`;

    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);

    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  // --------------------------------------------------
  // 10. IDENTIFY INVALID VALUES
  // --------------------------------------------------

  const isInvalidValue = (value) => {
    if (value === "") return true;

    if (typeof value !== "string") return false;

    return [
      "not-a-",
      "invalid-email",
      "abc123",
      "__INVALID_VALUE__",
      "__NOT_ALLOWED__"
    ].some((invalidValue) => value.includes(invalidValue));
  };

  // --------------------------------------------------
  // 11. QUALITY RECOMMENDATIONS
  // --------------------------------------------------

  const getRecommendations = () => {
    if (!validationResult) return [];

    const recommendations = [];

    if (validationResult.invalid_records === 0) {
      recommendations.push(
        "All generated records passed validation."
      );

      recommendations.push(
        "Your test data meets the configured field rules."
      );

      return recommendations;
    }

    const errorTypes = new Set();

    validationResult.results.forEach((result) => {
      result.errors.forEach((item) => {
        errorTypes.add(item.message);
      });
    });

    if (errorTypes.has("Required field is missing or empty.")) {
      recommendations.push(
        "Check required fields and ensure no mandatory values are empty."
      );
    }

    if (
      [...errorTypes].some((message) =>
        message.toLowerCase().includes("integer") ||
        message.toLowerCase().includes("number")
      )
    ) {
      recommendations.push(
        "Verify numeric data types and configured minimum and maximum values."
      );
    }

    if (errorTypes.has("Invalid email address.")) {
      recommendations.push(
        "Use a valid email format, such as user@example.com."
      );
    }

    if (errorTypes.has("Invalid phone number.")) {
      recommendations.push(
        "Check phone number format and use 10 to 15 digits."
      );
    }

    if (
      [...errorTypes].some((message) =>
        message.toLowerCase().includes("date")
      )
    ) {
      recommendations.push(
        "Use a valid date in YYYY-MM-DD format."
      );
    }

    if (
      errorTypes.has(
        "Value is not in the allowed values list."
      )
    ) {
      recommendations.push(
        "Use only values configured in the Allowed Values field."
      );
    }

    recommendations.push(
      "Review the record-wise errors and correct the invalid data before test execution."
    );

    return recommendations;
  };

  // --------------------------------------------------
  // 12. UI
  // --------------------------------------------------

  return (
    <section className="tdg-section">

      {/* Header */}

      <div className="tdg-header">
        <div>
          <h2>Test Data Generator</h2>

          <p>
            Generate valid, invalid, boundary and random test data
            using your own custom field rules.
          </p>
        </div>
      </div>

      {/* Custom Field Builder */}

      <div className="tdg-custom-builder">

        <div className="tdg-builder-header">
          <div>
            <h3>Custom Field Builder</h3>

            <p>
              Define the fields and validation rules for your test data.
            </p>
          </div>

          <button
            type="button"
            className="tdg-add-field-button"
            onClick={addField}
          >
            + Add Field
          </button>
        </div>

        {customFields.map((field, index) => (
          <div className="tdg-field-card" key={index}>

            <div className="tdg-field-top">
              <strong>Field {index + 1}</strong>

              <button
                type="button"
                className="tdg-remove-field-button"
                onClick={() => removeField(index)}
                disabled={customFields.length === 1}
              >
                Remove
              </button>
            </div>

            <div className="tdg-field-grid">

              <div className="tdg-control">
                <label>Field Name</label>

                <input
                  type="text"
                  placeholder="e.g. username"
                  value={field.name}
                  onChange={(event) =>
                    updateField(index, "name", event.target.value)
                  }
                />
              </div>

              <div className="tdg-control">
                <label>Data Type</label>

                <select
                  value={field.type}
                  onChange={(event) =>
                    updateField(index, "type", event.target.value)
                  }
                >
                  {dataTypes.map((type) => (
                    <option key={type} value={type}>
                      {type.charAt(0).toUpperCase() + type.slice(1)}
                    </option>
                  ))}
                </select>
              </div>

              {(field.type === "integer" || field.type === "number") && (
                <>
                  <div className="tdg-control">
                    <label>Minimum Value</label>

                    <input
                      type="number"
                      placeholder="Minimum"
                      value={field.min}
                      onChange={(event) =>
                        updateField(index, "min", event.target.value)
                      }
                    />
                  </div>

                  <div className="tdg-control">
                    <label>Maximum Value</label>

                    <input
                      type="number"
                      placeholder="Maximum"
                      value={field.max}
                      onChange={(event) =>
                        updateField(index, "max", event.target.value)
                      }
                    />
                  </div>
                </>
              )}

              {field.type === "string" && (
                <>
                  <div className="tdg-control">
                    <label>Minimum Length</label>

                    <input
                      type="number"
                      min="0"
                      placeholder="Minimum length"
                      value={field.minLength}
                      onChange={(event) =>
                        updateField(index, "minLength", event.target.value)
                      }
                    />
                  </div>

                  <div className="tdg-control">
                    <label>Maximum Length</label>

                    <input
                      type="number"
                      min="0"
                      placeholder="Maximum length"
                      value={field.maxLength}
                      onChange={(event) =>
                        updateField(index, "maxLength", event.target.value)
                      }
                    />
                  </div>
                </>
              )}

              <div className="tdg-control tdg-allowed-values">
                <label>Allowed Values (Optional)</label>

                <input
                  type="text"
                  placeholder="e.g. Active, Inactive, Pending"
                  value={field.allowedValues}
                  onChange={(event) =>
                    updateField(index, "allowedValues", event.target.value)
                  }
                />

                <small>
                  Enter multiple values separated by commas.
                </small>
              </div>

            </div>
          </div>
        ))}

      </div>

      {/* Generation Controls */}

      <div className="tdg-controls">

        <div className="tdg-control">
          <label htmlFor="tdg-test-type">
            Test Data Type
          </label>

          <select
            id="tdg-test-type"
            value={testType}
            onChange={(event) => setTestType(event.target.value)}
          >
            <option value="valid">Valid Data</option>
            <option value="invalid">Invalid Data</option>
            <option value="boundary">Boundary Data</option>
            <option value="random">Random Data</option>
          </select>
        </div>

        <div className="tdg-control">
          <label htmlFor="tdg-count">
            Number of Records
          </label>

          <input
            id="tdg-count"
            type="number"
            min="1"
            max="100"
            value={count}
            onChange={(event) => {
              const value = event.target.value;

              setCount(value === "" ? "" : Number(value));
            }}
          />
        </div>

        <button
          type="button"
          className="tdg-generate-button"
          onClick={generateData}
          disabled={
            loading ||
            count === "" ||
            Number(count) < 1 ||
            Number(count) > 100
          }
        >
          {loading ? "Generating..." : "Generate Test Data"}
        </button>

      </div>

      {error && (
        <div className="tdg-error">
          {error}
        </div>
      )}

      {/* Generated Results */}

      {records.length > 0 && (

        <div className="tdg-results">

          <div className="tdg-results-header">

            <div>
              <h3>Generated Test Data</h3>

              <p>
                Type: <strong>{generatedType.toUpperCase()}</strong>
                {" | "}
                Total Records: <strong>{records.length}</strong>
              </p>
            </div>

            <div className="tdg-export-actions">

              <button
                type="button"
                className="tdg-validate-button"
                onClick={validateGeneratedData}
                disabled={validationLoading || loading}
              >
                {validationLoading
                  ? "Validating..."
                  : "Validate Test Data"}
              </button>

              <button
                type="button"
                className="tdg-download-button"
                onClick={downloadJSON}
              >
                Download JSON
              </button>

              <button
                type="button"
                className="tdg-csv-button"
                onClick={downloadCSV}
              >
                Download CSV
              </button>

            </div>

          </div>

          {/* Generated Data Table */}

          <div className="tdg-table-container">

            <table className="tdg-table">

              <thead>
                <tr>
                  <th>#</th>

                  {generatedFields.map((field) => (
                    <th key={field}>{field}</th>
                  ))}
                </tr>
              </thead>

              <tbody>

                {records.map((record, index) => (
                  <tr key={index}>

                    <td>{index + 1}</td>

                    {generatedFields.map((field) => {
                      const value = record[field];

                      return (
                        <td
                          key={field}
                          className={
                            isInvalidValue(value)
                              ? "tdg-invalid-value"
                              : ""
                          }
                        >
                          {String(value ?? "—")}
                        </td>
                      );
                    })}

                  </tr>
                ))}

              </tbody>

            </table>

          </div>

          <p className="tdg-note">
            Note: Invalid and boundary values are intentionally
            generated for negative and edge-case testing.
          </p>

          {/* Validation Error */}

          {validationError && (
            <div className="tdg-error">
              {validationError}
            </div>
          )}

          {/* Validation Report */}

          {validationResult && (

            <div className="tdg-validation-panel">

              {/* Report Header */}

              <div className="tdg-validation-header">

                <div>
                  <h3>Test Data Quality Report</h3>

                  <p>
                    Validation results based on your custom field rules.
                  </p>
                </div>

                <div className="tdg-quality-score">

                  <span>Quality Score</span>

                  <strong>
                    {validationResult.quality_score}/100
                  </strong>

                </div>

              </div>

              {/* Summary Cards */}

              <div className="tdg-validation-summary">

                <div className="tdg-summary-card">
                  <span>Total Records</span>

                  <strong>
                    {validationResult.total_records}
                  </strong>
                </div>

                <div className="tdg-summary-card tdg-valid-card">
                  <span>Valid Records</span>

                  <strong>
                    {validationResult.valid_records}
                  </strong>
                </div>

                <div className="tdg-summary-card tdg-invalid-card">
                  <span>Invalid Records</span>

                  <strong>
                    {validationResult.invalid_records}
                  </strong>
                </div>

              </div>

              {/* Quality Progress Bar */}

              <div className="tdg-quality-progress">

                <div
                  className="tdg-quality-progress-fill"
                  style={{
                    width: `${Math.max(
                      0,
                      Math.min(100, validationResult.quality_score)
                    )}%`
                  }}
                />

              </div>

              {/* Record-wise Validation */}

              <h4>Record-wise Validation Details</h4>

              <div className="tdg-validation-records">

                {validationResult.results.map((result) => (

                  <div
                    className="tdg-validation-record"
                    key={result.record_number}
                  >

                    <div className="tdg-validation-record-header">

                      <strong>
                        Record #{result.record_number}
                      </strong>

                      <span
                        className={
                          result.status === "valid"
                            ? "tdg-status-valid"
                            : "tdg-status-invalid"
                        }
                      >
                        {result.status.toUpperCase()}
                      </span>

                    </div>

                    {result.errors.length === 0 ? (

                      <p className="tdg-no-errors">
                        All fields passed validation.
                      </p>

                    ) : (

                      <div className="tdg-validation-errors">

                        {result.errors.map((item, index) => (

                          <div
                            className="tdg-validation-error-item"
                            key={`${item.field}-${index}`}
                          >

                            <strong>{item.field}</strong>

                            <span>
                              Value: {String(item.value ?? "Missing")}
                            </span>

                            <p>{item.message}</p>

                          </div>

                        ))}

                      </div>

                    )}

                  </div>

                ))}

              </div>

              {/* Quality Recommendations */}

              <div className="tdg-recommendations">

                <h4>Quality Recommendations</h4>

                <ul>
                  {getRecommendations().map((recommendation, index) => (
                    <li key={index}>
                      {recommendation}
                    </li>
                  ))}
                </ul>

              </div>

            </div>

          )}

        </div>

      )}

    </section>
  );
}

export default TestDataGenerator;
