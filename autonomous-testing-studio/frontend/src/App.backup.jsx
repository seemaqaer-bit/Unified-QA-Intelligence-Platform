
import { useEffect, useState } from "react";
import Projects from "./components/Projects";
import TestCases from "./components/TestCases";
import Reports from "./components/Reports";


function App() {
  const [backendStatus, setBackendStatus] = useState("Checking...");
  const [activePage, setActivePage] = useState("Dashboard");

  useEffect(() => {
    fetch("http://127.0.0.1:8010/health")
      .then((response) => {
        if (!response.ok) {
          throw new Error("Backend unavailable");
        }
        return response.json();
      })
      .then((data) => setBackendStatus(data.status))
      .catch(() => setBackendStatus("Disconnected"));
  }, []);

  const navigationItems = [
    "Dashboard",
    "Projects",
    "Requirements",
    "Test Cases",
    "Test Execution",
    "Reports",
    "Settings",
  ];

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-icon">AI</span>
          <div>
            <h2>Autonomous</h2>
            <p>Testing Studio</p>
          </div>
        </div>

        <nav>
          {navigationItems.map((item) => (
            <div
              key={item}
              className={`nav-item ${activePage === item ? "active" : ""}`}
              onClick={() => setActivePage(item)}
            >
              {item}
            </div>
          ))}
        </nav>

        <div className="sidebar-footer">
          Independent QA Platform
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div>
            <p className="eyebrow">AUTONOMOUS QUALITY ENGINEERING</p>
            <h1>{activePage}</h1>
          </div>

          <div className="profile">QA Workspace</div>
        </header>

        {activePage === "Projects" ? (
            <Projects />
         ) : activePage === "Test Cases" ? (
            <TestCases />
         ) : activePage === "Reports" ? (
            <Reports />
         ) : activePage === "Dashboard" ? (
          <>
            <section className="welcome">
              <div>
                <p className="eyebrow">WELCOME TO YOUR WORKSPACE</p>
                <h2>AI Autonomous Testing Studio</h2>
                <p>
                  Transform requirements into test cases, automated scripts
                  and actionable quality insights.
                </p>
              </div>

              <div className="welcome-symbol">AI</div>
            </section>

            <section className="status-grid">
              <article className="status-card">
                <span className="card-label">Backend Service</span>
                <strong
                  className={
                    backendStatus === "healthy" ? "online" : "offline"
                  }
                >
                  {backendStatus}
                </strong>
                <small>127.0.0.1:8010</small>
              </article>

              <article className="status-card">
                <span className="card-label">Projects</span>
                <strong>—</strong>
                <small>Project workspace</small>
              </article>

              <article className="status-card">
                <span className="card-label">Requirements</span>
                <strong>—</strong>
                <small>Requirement intelligence</small>
              </article>

              <article className="status-card">
                <span className="card-label">Test Executions</span>
                <strong>—</strong>
                <small>Execution monitoring</small>
              </article>
            </section>

            <section className="workspace-card">
              <h2>Testing Lifecycle</h2>

              <div className="lifecycle">
                {[
                  "Requirements",
                  "Test Design",
                  "Automation",
                  "Execution",
                  "Analysis",
                ].map((step, index) => (
                  <div className="lifecycle-step" key={step}>
                    <span>{String(index + 1).padStart(2, "0")}</span>
                    <strong>{step}</strong>
                  </div>
                ))}
              </div>

              <p className="note">
                Your autonomous testing workspace is ready for configuration.
              </p>
            </section>
          </>
        ) : (
          <section className="workspace-card">
            <h2>{activePage}</h2>
            <p>
              This module will be developed in the next development phase.
            </p>
          </section>
        )}
      </main>
    </div>
  );
}

export default App;
