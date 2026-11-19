
import { useEffect, useState } from "react";
import { apiFetch } from "../services/apiClient";



function ExecutionAuthorization({ projectId, onAuthorizationChange }) {
  const [authorizations, setAuthorizations] = useState([]);
  const [authorizedBy, setAuthorizedBy] = useState("");
  const [authorizationScope, setAuthorizationScope] = useState("");
  const [expiresAt, setExpiresAt] = useState("");
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const [activationId, setActivationId] = useState("");
  const [activationActor, setActivationActor] = useState("");
  const [activationConfirmed, setActivationConfirmed] = useState(false);
  const [revocationId, setRevocationId] = useState("");
    const [revocationActor, setRevocationActor] = useState("");
    const [revocationReason, setRevocationReason] = useState("");
    const [revoking, setRevoking] = useState(false);

    const [authorizationHistory, setAuthorizationHistory] = useState({});
    const [historyLoadingId, setHistoryLoadingId] = useState(null);

  const loadAuthorizations = async () => {
    if (!projectId) {
      setAuthorizations([]);
      return;
    }

    try {
      const response = await apiFetch(
        `/api/projects/${encodeURIComponent(projectId)}/authorizations/`
      );

      if (!response.ok) {
        throw new Error("Unable to load authorization records.");
      }

      const data = await response.json();
      setAuthorizations(data.authorizations || []);
    } catch (err) {
      setError(err.message);
    }
  };

  useEffect(() => {
    setError("");
    setMessage("");
    setActivationId("");
    setActivationActor("");
    setActivationConfirmed(false);
    loadAuthorizations();
  }, [projectId]);

  const createAuthorization = async (event) => {
    event.preventDefault();
    setLoading(true);
    setError("");
    setMessage("");

    try {
      const response = await apiFetch(
        `/api/projects/${encodeURIComponent(projectId)}/authorizations/`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            authorized_by: authorizedBy.trim(),
            authorization_scope: authorizationScope.trim(),
            expires_at: expiresAt
            ? new Date(expiresAt).toISOString()
            : null,
          }),
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || "Unable to create authorization request."
        );
      }

      setMessage(data.message);
      setAuthorizedBy("");
      setExpiresAt("");
      setAuthorizationScope("");

      await loadAuthorizations();

    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const activateAuthorization = async (event) => {
    event.preventDefault();

    if (!activationConfirmed) {
      setError("Explicit authorization confirmation is required.");
      return;
    }

    setLoading(true);
    setError("");
    setMessage("");

    try {
      const response = await apiFetch(
        `/api/projects/${encodeURIComponent(projectId)}/authorizations/${encodeURIComponent(activationId)}/activate`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            actor: activationActor.trim(),
            confirm_authorization: true,
            comment: "Explicit activation confirmed through the application UI.",
          }),
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || "Unable to activate authorization."
        );
      }

      setMessage(data.message);
      setActivationId("");
      setActivationActor("");
      setActivationConfirmed(false);

      await loadAuthorizations();

      if (onAuthorizationChange) {
        onAuthorizationChange();
      }

    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const revokeAuthorization = async (event) => {
  event.preventDefault();

  if (!revocationActor.trim() || revocationActor.trim().length < 2) {
    setError("Enter the recorded authorizing person's name.");
    return;
  }

  if (!revocationReason.trim() || revocationReason.trim().length < 5) {
    setError("A revocation reason of at least 5 characters is required.");
    return;
  }

  setRevoking(true);
  setError("");
  setMessage("");

  try {
    const response = await apiFetch(
      `/api/projects/${encodeURIComponent(projectId)}/authorizations/${encodeURIComponent(revocationId)}/revoke`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          actor: revocationActor.trim(),
          reason: revocationReason.trim(),
        }),
      }
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.detail || "Unable to revoke authorization.");
    }

    setMessage(data.message);
    setRevocationId("");
    setRevocationActor("");
    setRevocationReason("");

    await loadAuthorizations();

    if (onAuthorizationChange) {
      onAuthorizationChange();
    }
  } catch (err) {
    setError(err.message);
  } finally {
    setRevoking(false);
  }
};

const loadAuthorizationHistory = async (authorizationId) => {
  setHistoryLoadingId(authorizationId);
  setError("");

  try {
    const response = await apiFetch(
      `/api/projects/${encodeURIComponent(projectId)}/authorizations/${encodeURIComponent(authorizationId)}/history`
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.detail || "Unable to load authorization history.");
    }

    setAuthorizationHistory((previous) => ({
      ...previous,
      [authorizationId]: data.history || [],
    }));
  } catch (err) {
    setError(err.message);
  } finally {
    setHistoryLoadingId(null);
  }
    };

  if (!projectId) {
    return <section className="workspace-card">
      Select a project to manage authorization.
    </section>;
  }

  return (
    <section className="workspace-card execution-authorization">
      <h2>Project Test Authorization</h2>

      <p>
        Testing is permitted only after an authorized person
        explicitly activates an authorization request.
      </p>

      {message && (
        <div className="success-message">{message}</div>
      )}

      {error && (
        <div className="error-message">{error}</div>
      )}

      <h3>Create Authorization Request</h3>

      <form onSubmit={createAuthorization}>
        <label>Authorized Person</label>
        <input
          type="text"
          value={authorizedBy}
          onChange={(event) => setAuthorizedBy(event.target.value)}
          minLength={2}
          maxLength={100}
          required
          placeholder="Name of the authorizing person"
        />

        <label>Authorization Scope</label>
        <textarea
          value={authorizationScope}
          onChange={(event) => setAuthorizationScope(event.target.value)}
          minLength={10}
          maxLength={2000}
          required
          placeholder="Specify the exact application and permitted testing activities"
          rows={4}
        />
        <label>Authorization Expiry (Optional)</label>
            <input
            type="datetime-local"
            value={expiresAt}
            onChange={(event) => setExpiresAt(event.target.value)}
            min={new Date(Date.now() + 60000).toISOString().slice(0, 16)}
            />
            <small>
            Leave empty for an authorization without an expiry date.
            </small>
        <button type="submit" disabled={loading}>
          {loading ? "Processing..." : "Create Authorization Request"}
        </button>
      </form>

      <hr />

      <h3>Authorization Records</h3>

      {authorizations.length === 0 ? (
        <p>No authorization records found.</p>
      ) : (
        authorizations.map((item) => (
          <div className="authorization-record" key={item.id}>
            <strong>Authorization #{item.id}</strong>
            <p>Status: {item.status}</p>
            <p>Authorized by: {item.authorized_by}</p>
            <p>Application: {item.application_url}</p>
            <p>Environment: {item.environment}</p>
            <p>Scope: {item.authorization_scope}</p>

            {item.expires_at && (
              <p>Expires: {item.expires_at}</p>
            )}

            {item.status === "pending" && (
              <button
                type="button"
                onClick={() => {
                  setActivationId(String(item.id));
                  setActivationActor(item.authorized_by);
                  setActivationConfirmed(false);
                  setError("");
                }}
              >
                Activate Authorization
              </button>
            )}
            <button
            type="button"
            onClick={() => loadAuthorizationHistory(item.id)}
            disabled={historyLoadingId === item.id}
            >
            {historyLoadingId === item.id
                ? "Loading History..."
                : "View Authorization History"}
            </button>

            {item.status === "active" && (
            <button
                type="button"
                onClick={() => {
                setRevocationId(String(item.id));
                setRevocationActor(item.authorized_by);
                setRevocationReason("");
                setError("");
                }}
            >
                Revoke Authorization
            </button>
            )}

            {authorizationHistory[item.id] && (
            <div className="authorization-history">
                <h4>Authorization Audit History</h4>

                {authorizationHistory[item.id].length === 0 ? (
                <p>No authorization events recorded.</p>
                ) : (
                authorizationHistory[item.id].map((event) => (
                    <div key={event.id}>
                    <strong>{event.event_type}</strong>
                    <p>Actor: {event.actor}</p>
                    <p>Comment: {event.comment || "No comment"}</p>
                    <small>{event.event_at}</small>
                    </div>
                ))
                )}
            </div>
            )}
          </div>
        ))
      )}
        {revocationId && (
            <>
                <hr />

                <h3>Confirm Authorization Revocation</h3>

                <form onSubmit={revokeAuthorization}>
                <label>Recorded Authorizing Person</label>
                <input
                    type="text"
                    value={revocationActor}
                    onChange={(event) => setRevocationActor(event.target.value)}
                    minLength={2}
                    maxLength={100}
                    required
                />

                <label>Reason for Revocation</label>
                <textarea
                    value={revocationReason}
                    onChange={(event) => setRevocationReason(event.target.value)}
                    minLength={5}
                    maxLength={1000}
                    rows={3}
                    placeholder="Explain why testing authorization is being revoked."
                    required
                />

                <button type="submit" disabled={revoking}>
                    {revoking ? "Revoking..." : "Confirm Revocation"}
                </button>

                <button
                    type="button"
                    onClick={() => {
                    setRevocationId("");
                    setRevocationActor("");
                    setRevocationReason("");
                    }}
                >
                    Cancel
                </button>
                </form>
            </>
            )}
      {activationId && (
        <>
          <hr />

          <h3>Confirm Authorization Activation</h3>

          <form onSubmit={activateAuthorization}>
            <label>Authorizing Person</label>
            <input
              type="text"
              value={activationActor}
              onChange={(event) => setActivationActor(event.target.value)}
              required
            />

            <label>
              <input
                type="checkbox"
                checked={activationConfirmed}
                onChange={(event) =>
                  setActivationConfirmed(event.target.checked)
                }
              />
              I confirm that this person has explicitly authorized
              testing within the stated scope.
            </label>

            <button type="submit" disabled={loading}>
              Confirm and Activate
            </button>

            <button
              type="button"
              onClick={() => setActivationId("")}
            >
              Cancel
            </button>
          </form>
        </>
      )}
    </section>
  );
}

export default ExecutionAuthorization;
