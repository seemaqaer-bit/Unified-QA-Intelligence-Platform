import { useEffect, useState } from "react";
import { apiFetch } from "../services/apiClient";



function JavaScriptAutomation({ projectId, testCase }) {
  const [script, setScript] = useState(null);
  const [scriptContent, setScriptContent] = useState("");

  const [reviewer, setReviewer] = useState("");
  const [reviewComment, setReviewComment] = useState("");

  const [reportFile, setReportFile] = useState(null);
  const [importResult, setImportResult] = useState(null);

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [reviewing, setReviewing] = useState(false);
  const [importing, setImporting] = useState(false);

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const approvedTestCase = testCase.review_status === "approved";

  const scriptUrl =
    `/api/projects/${encodeURIComponent(projectId)}/test-cases/` +
    `${encodeURIComponent(testCase.id)}/javascript-scripts/`;

  async function loadScript() {
    if (!projectId || !approvedTestCase) return;

    setLoading(true);
    setError("");

    try {
      const response = await apiFetch(scriptUrl);
      const data = await response.json();

      if (response.status === 404) {
        setScript(null);
        setScriptContent("");
        return;
      }

      if (!response.ok) {
        throw new Error(data.detail || "Unable to load JavaScript script.");
      }

      setScript(data);
      setScriptContent(data.script_content || "");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setScript(null);
    setScriptContent("");
    setImportResult(null);

    loadScript();
  }, [projectId, testCase.id, testCase.review_status]);

  async function handleSaveScript() {
    if (!scriptContent.trim()) {
      setError("Enter JavaScript Playwright test code first.");
      return;
    }

    setSaving(true);
    setError("");
    setSuccess("");

    try {
      const response = await apiFetch(scriptUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          script_content: scriptContent,
        }),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Unable to save JavaScript script.");
      }

      setSuccess(
        `Script version ${data.version} saved. Review is pending.`
      );

      await loadScript();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handleReview(decision) {
    if (!reviewer.trim() || reviewer.trim().length < 2) {
      setError("Enter a valid reviewer name.");
      return;
    }

    if (decision === "rejected" && !reviewComment.trim()) {
      setError("A comment is required when rejecting a script.");
      return;
    }

    if (!script) return;

    setReviewing(true);
    setError("");
    setSuccess("");

    try {
      const response = await apiFetch(
        `${scriptUrl}${encodeURIComponent(script.id)}/review`,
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
        throw new Error(data.detail || "Script review failed.");
      }

      setSuccess(`JavaScript script ${decision} successfully.`);
      setReviewer("");
      setReviewComment("");

      await loadScript();
    } catch (err) {
      setError(err.message);
    } finally {
      setReviewing(false);
    }
  }

  async function handleImportReport() {
    if (!script || !reportFile) {
      setError("Select a Playwright JSON report file.");
      return;
    }

    if (script.review_status !== "approved" || !script.hash_valid) {
      setError("Only an approved script with a valid hash can import reports.");
      return;
    }

    const formData = new FormData();
    formData.append("script_version", String(script.version));
    formData.append("report_file", reportFile);

    setImporting(true);
    setError("");
    setSuccess("");
    setImportResult(null);

    try {
      const response = await apiFetch(
        `${scriptUrl}${encodeURIComponent(script.id)}/import-report`,
        {
          method: "POST",
          body: formData,
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Report import failed.");
      }

      setImportResult(data);
      setSuccess("Playwright report imported successfully.");
      setReportFile(null);

      const fileInput = document.getElementById(
        `report-file-${testCase.id}`
      );

      if (fileInput) fileInput.value = "";

    } catch (err) {
      setError(err.message);
    } finally {
      setImporting(false);
    }
  }

  if (!approvedTestCase) {
    return null;
  }

  return (
    <section className="js-automation-panel">
      <div className="js-automation-heading">
        <div>
          <h4>JavaScript Playwright Automation</h4>
          <p>
            Create, review and manage automation scripts for this test case.
          </p>
        </div>

        {script && (
          <span className={`review-status ${script.review_status}`}>
            {script.review_status}
          </span>
        )}
      </div>

      {error && (
        <div className="project-message error">
          {error}
        </div>
      )}

      {success && (
        <div className="project-message success">
          {success}
        </div>
      )}

      {loading ? (
        <p>Loading JavaScript script...</p>
      ) : (
        <>
          <label>
            JavaScript Playwright Test Script

            <textarea
              value={scriptContent}
              onChange={(event) => setScriptContent(event.target.value)}
              placeholder="Write your approved test case as a JavaScript Playwright test..."
              rows={12}
              spellCheck={false}
            />
          </label>

          <div className="js-automation-actions">
            <button
              type="button"
              onClick={handleSaveScript}
              disabled={saving || !scriptContent.trim()}
            >
              {saving
                ? "Saving..."
                : script
                  ? "Save New Version"
                  : "Save JavaScript Script"}
            </button>
          </div>

          {script && (
            <>
              <div className="js-script-information">
                <p>
                  <strong>Script ID:</strong> {script.id}
                </p>

                <p>
                  <strong>Version:</strong> {script.version}
                </p>

                <p>
                  <strong>Review Status:</strong> {script.review_status}
                </p>

                <p>
                  <strong>Integrity:</strong>{" "}
                  {script.hash_valid ? "Valid" : "Invalid"}
                </p>
              </div>

              {script.review_status === "pending" && (
                <div className="js-script-review">
                  <h5>JavaScript Script Review</h5>

                  <label>
                    Reviewer Name

                    <input
                      value={reviewer}
                      onChange={(event) =>
                        setReviewer(event.target.value)
                      }
                      placeholder="Enter reviewer name"
                      maxLength={100}
                    />
                  </label>

                  <label>
                    Review Comment

                    <textarea
                      value={reviewComment}
                      onChange={(event) =>
                        setReviewComment(event.target.value)
                      }
                      placeholder="Enter review observations or rejection reason"
                      maxLength={2000}
                      rows={3}
                    />
                  </label>

                  <div className="review-actions">
                    <button
                      type="button"
                      disabled={reviewing || !script.hash_valid}
                      onClick={() => handleReview("approved")}
                    >
                      {reviewing ? "Saving..." : "Approve Script"}
                    </button>

                    <button
                      type="button"
                      disabled={reviewing}
                      onClick={() => handleReview("rejected")}
                    >
                      {reviewing ? "Saving..." : "Reject Script"}
                    </button>
                  </div>
                </div>
              )}

              {script.review_status === "approved" && (
                <div className="js-report-import">
                  <h5>Import External Playwright Report</h5>

                  <p>
                    Upload the JSON report generated by Playwright Test.
                    This workflow imports results; it does not execute
                    JavaScript on the backend host.
                  </p>

                  <label>
                    Playwright JSON Report

                    <input
                      id={`report-file-${testCase.id}`}
                      type="file"
                      accept=".json,application/json"
                      onChange={(event) =>
                        setReportFile(event.target.files?.[0] || null)
                      }
                    />
                  </label>

                  <button
                    type="button"
                    onClick={handleImportReport}
                    disabled={
                      importing ||
                      !reportFile ||
                      !script.hash_valid
                    }
                  >
                    {importing ? "Importing..." : "Import Report"}
                  </button>
                </div>
              )}
            </>
          )}
        </>
      )}

      {importResult && (
        <div className="js-import-result">
          <h5>Import Result</h5>

          <p>
            <strong>Execution ID:</strong>{" "}
            {importResult.execution_id}
          </p>

          <p>
            <strong>Status:</strong> {importResult.status}
          </p>

          <p>
            <strong>Duration:</strong>{" "}
            {importResult.duration_ms} ms
          </p>

          <p>
            <strong>Flaky:</strong>{" "}
            {importResult.flaky ? "Yes" : "No"}
          </p>

          <p>{importResult.message}</p>
        </div>
      )}
    </section>
  );
}

export default JavaScriptAutomation;
