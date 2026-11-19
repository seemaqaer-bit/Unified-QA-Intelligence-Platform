import "./Settings.css";
import { API_BASE_URL } from "../config/api";
import { version as frontendVersion } from "../../package.json";

function Settings({ backendStatus }) {
  const isProduction = import.meta.env.PROD;
  const environment = import.meta.env.MODE || "unknown";
  const usesEnvironmentVariable = Boolean(
    import.meta.env.VITE_API_BASE_URL?.trim()
  );

  const statusLabel =
    backendStatus === "healthy"
      ? "Connected"
      : backendStatus === "Disconnected"
        ? "Disconnected"
        : "Checking";

  const statusClass =
    backendStatus === "healthy"
      ? "settings-status-connected"
      : backendStatus === "Disconnected"
        ? "settings-status-disconnected"
        : "settings-status-checking";

  return (
    <section className="settings-page">
      <header className="settings-heading">
        <p className="eyebrow">PLATFORM CONFIGURATION</p>
        <h2>Settings &amp; Diagnostics</h2>
        <p>
          Review application configuration, backend connectivity and
          platform security settings.
        </p>
      </header>

      <section className="settings-section">
        <h3>Application Information</h3>

        <div className="settings-grid">
          <article className="settings-card">
            <span className="settings-label">Frontend Application</span>
            <strong>Autonomous Testing Studio</strong>
            <p>Version {frontendVersion}</p>
          </article>

          <article className="settings-card">
            <span className="settings-label">Runtime Environment</span>
            <strong>{environment}</strong>
            <p>
              {isProduction
                ? "Production build"
                : "Development build"}
            </p>
          </article>

          <article className="settings-card">
            <span className="settings-label">Backend Service</span>
            <strong className={statusClass}>{statusLabel}</strong>
            <p>Health endpoint: /health</p>
          </article>
        </div>
      </section>

      <section className="settings-section">
        <h3>API Configuration</h3>

        <article className="settings-card settings-wide-card">
          <span className="settings-label">Backend API Base URL</span>
          <strong className="settings-endpoint" title={API_BASE_URL}>
            {API_BASE_URL}
          </strong>
          <p>
            Configuration source:{" "}
            {usesEnvironmentVariable
              ? "VITE_API_BASE_URL environment variable"
              : "Application development fallback"}
          </p>
          <p>
            API requests are routed through the centralized frontend API
            client.
          </p>
        </article>
      </section>

      <section className="settings-section">
        <h3>Security Configuration</h3>

        <div className="settings-grid">
          <article className="settings-card">
            <span className="settings-label">HTTPS Enforcement</span>
            <strong className="settings-security-status">
              {isProduction ? "Enforced" : "Not enforced in development"}
            </strong>
            <p>
              HTTPS is mandatory for production API endpoints. Local
              development may use HTTP.
            </p>
          </article>

          <article className="settings-card">
            <span className="settings-label">API Request Origin</span>
            <strong className="settings-security-status">
              Restricted
            </strong>
            <p>
              The shared API client accepts relative API paths and rejects
              external URL targets.
            </p>
          </article>

          <article className="settings-card">
            <span className="settings-label">Configuration Editing</span>
            <strong>Read-only</strong>
            <p>
              Runtime secrets and authorization settings cannot be changed
              from this screen.
            </p>
          </article>
        </div>
      </section>

      <section className="settings-note" aria-label="Security guidance">
        <h3>Security Guidance</h3>
        <p>
          Never store passwords, API tokens, private keys or other secrets
          in VITE_ environment variables. Frontend environment variables
          are included in browser-accessible build assets.
        </p>
        <p>
          Configure the API endpoint through the deployment environment.
          Development settings use the frontend environment configuration.
          Production deployments require an HTTPS backend.
        </p>
        <p>
          Database configuration, execution authorization and backend
          security policies remain managed by the backend environment.
        </p>
      </section>
    </section>
  );
}

export default Settings;
