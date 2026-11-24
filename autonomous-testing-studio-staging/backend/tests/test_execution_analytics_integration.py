
import sqlite3

from fastapi.testclient import TestClient

from backend.main import app
import backend.routers.execution_analytics as analytics_router


def test_consolidated_execution_analytics_and_pdf(
    monkeypatch,
    tmp_path
):
    db_path = tmp_path / "analytics_integration.db"

    conn = sqlite3.connect(db_path)

    conn.executescript("""
        CREATE TABLE projects (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            application_url TEXT,
            environment TEXT
        );

        CREATE TABLE extracted_requirements (
            id INTEGER PRIMARY KEY,
            project_id INTEGER NOT NULL,
            requirement_key TEXT,
            title TEXT,
            review_status TEXT
        );

        CREATE TABLE acceptance_criteria (
            id INTEGER PRIMARY KEY,
            requirement_id INTEGER NOT NULL,
            criterion_key TEXT,
            description TEXT
        );

        CREATE TABLE test_cases (
            id INTEGER PRIMARY KEY,
            project_id INTEGER NOT NULL,
            requirement_id INTEGER,
            title TEXT,
            review_status TEXT,
            acceptance_criterion_id INTEGER
        );

        CREATE TABLE test_executions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            execution_name TEXT,
            application_url TEXT,
            status TEXT,
            started_at TEXT,
            completed_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE execution_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id INTEGER NOT NULL,
            test_case_id INTEGER,
            status TEXT,
            error_message TEXT,
            duration_ms INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        INSERT INTO projects (
            id, name, application_url, environment
        )
        VALUES (
            1,
            'Analytics Integration Project',
            'https://qa.example.net',
            'staging'
        );

        INSERT INTO extracted_requirements (
            id, project_id, requirement_key, title, review_status
        )
        VALUES (
            1, 1, 'REQ-001', 'Login functionality', 'approved'
        );

        INSERT INTO acceptance_criteria (
            id, requirement_id, criterion_key, description
        )
        VALUES
            (1, 1, 'AC-001', 'Valid login should succeed'),
            (2, 1, 'AC-002', 'Invalid login should be rejected');

        INSERT INTO test_cases (
            id, project_id, requirement_id,
            title, review_status, acceptance_criterion_id
        )
        VALUES
            (10, 1, 1, 'Valid login test', 'approved', 1),
            (11, 1, 1, 'Invalid login test', 'pending', 2);

        INSERT INTO test_executions (
            id, project_id, execution_name,
            application_url, status, started_at, completed_at
        )
        VALUES (
            1, 1, 'Analytics E2E Run',
            'https://qa.example.net',
            'completed',
            CURRENT_TIMESTAMP,
            CURRENT_TIMESTAMP
        );

        INSERT INTO execution_results (
            execution_id, test_case_id, status, duration_ms
        )
        VALUES
            (1, 10, 'passed', 300),
            (1, 11, 'failed', 500);
    """)

    conn.commit()
    conn.close()

    def test_connection():
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    monkeypatch.setattr(
        analytics_router,
        "get_connection",
        test_connection
    )

    with TestClient(app) as client:

        # --------------------------------
        # 1. EXECUTION OVERVIEW
        # --------------------------------

        overview_response = client.get(
            "/api/projects/1/analytics/overview"
        )

        assert overview_response.status_code == 200, (
            overview_response.text
        )

        overview = overview_response.json()

        assert overview["project_id"] == 1
        assert overview["project_name"] == (
            "Analytics Integration Project"
        )

        summary = overview["summary"]

        assert summary["total_executions"] == 1
        assert summary["total_test_results"] == 2
        assert summary["passed_count"] == 1
        assert summary["failed_count"] == 1
        assert summary["success_rate"] == 50.0
        assert summary["failure_rate"] == 50.0
        assert summary["failure_count"] == 1

        assert len(overview["daily_trends"]) == 1

        # --------------------------------
        # 2. REQUIREMENT COVERAGE
        # --------------------------------

        coverage_response = client.get(
            "/api/projects/1/analytics/requirement-coverage"
        )

        assert coverage_response.status_code == 200, (
            coverage_response.text
        )

        coverage_data = coverage_response.json()

        coverage = coverage_data["summary"]

        assert coverage["total_requirements"] == 1
        assert coverage["total_criteria"] == 2
        assert coverage["linked_criteria"] == 2
        assert coverage["approved_covered_criteria"] == 1

        assert coverage["uncovered_criteria"] == 1
        assert coverage["criteria_needing_approval"] == 1

        assert coverage["total_test_cases"] == 2
        assert coverage["approved_test_cases"] == 1
        assert coverage["pending_test_cases"] == 1

        assert coverage["linked_coverage_percent"] == 100.0
        assert coverage["approved_coverage_percent"] == 50.0

        assert len(coverage_data["requirements"]) == 1

        # --------------------------------
        # 3. CONSOLIDATED HEALTH REPORT
        # --------------------------------

        health_response = client.get(
            "/api/projects/1/analytics/health-report"
        )

        assert health_response.status_code == 200, (
            health_response.text
        )

        health = health_response.json()

        assert health["project_id"] == 1
        assert health["report_period_days"] == 30

        assert health["requirement_coverage"][
            "total_criteria"
        ] == 2

        assert health["requirement_coverage"][
            "approved_covered_criteria"
        ] == 1

        assert health["test_case_review"][
            "approved_test_cases"
        ] == 1

        assert health["test_case_review"][
            "pending_test_cases"
        ] == 1

        assert health["execution_analytics"][
            "total_test_results"
        ] == 2

        assert health["execution_analytics"][
            "success_rate"
        ] == 50.0

        assert health["overall_status"] == "needs_attention"

        assert len(health["health_indicators"]) == 3

        # --------------------------------
        # 4. FAILURE HOTSPOTS
        # --------------------------------

        hotspot_response = client.get(
            "/api/projects/1/analytics/failure-hotspots"
        )

        assert hotspot_response.status_code == 200, (
            hotspot_response.text
        )

        hotspots = hotspot_response.json()

        assert hotspots["total_hotspots"] == 1

        assert hotspots["failure_hotspots"][0][
            "test_case_id"
        ] == 11

        # --------------------------------
        # 5. PDF GENERATION
        # --------------------------------

        pdf_response = client.get(
            "/api/projects/1/analytics/health-report/pdf"
        )

        assert pdf_response.status_code == 200, (
            pdf_response.text
        )

        assert pdf_response.headers[
            "content-type"
        ] == "application/pdf"

        assert pdf_response.content.startswith(b"%PDF-")

        assert len(pdf_response.content) > 100

        assert "attachment" in pdf_response.headers[
            "content-disposition"
        ]

        assert (
            "qa-health-report-project-1.pdf"
            in pdf_response.headers["content-disposition"]
        )
def test_analytics_empty_project_and_invalid_project(
    monkeypatch,
    tmp_path
):
    db_path = tmp_path / "analytics_empty.db"

    conn = sqlite3.connect(db_path)

    conn.executescript("""
        CREATE TABLE projects (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            application_url TEXT,
            environment TEXT
        );

        CREATE TABLE extracted_requirements (
            id INTEGER PRIMARY KEY,
            project_id INTEGER NOT NULL,
            requirement_key TEXT,
            title TEXT,
            review_status TEXT
        );

        CREATE TABLE acceptance_criteria (
            id INTEGER PRIMARY KEY,
            requirement_id INTEGER NOT NULL,
            criterion_key TEXT,
            description TEXT
        );

        CREATE TABLE test_cases (
            id INTEGER PRIMARY KEY,
            project_id INTEGER NOT NULL,
            requirement_id INTEGER,
            title TEXT,
            review_status TEXT,
            acceptance_criterion_id INTEGER
        );

        CREATE TABLE test_executions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            execution_name TEXT,
            application_url TEXT,
            status TEXT,
            started_at TEXT,
            completed_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE execution_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id INTEGER NOT NULL,
            test_case_id INTEGER,
            status TEXT,
            error_message TEXT,
            duration_ms INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        INSERT INTO projects (
            id, name, application_url, environment
        )
        VALUES (
            1,
            'Empty Analytics Project',
            'https://qa.example.net',
            'staging'
        );
    """)

    conn.commit()
    conn.close()

    def test_connection():
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    monkeypatch.setattr(
        analytics_router,
        "get_connection",
        test_connection
    )

    with TestClient(app) as client:

        # 1. Empty execution overview

        response = client.get(
            "/api/projects/1/analytics/overview"
        )

        assert response.status_code == 200

        data = response.json()

        assert data["summary"]["total_executions"] == 0
        assert data["summary"]["total_test_results"] == 0
        assert data["summary"]["passed_count"] == 0
        assert data["summary"]["failed_count"] == 0
        assert data["summary"]["success_rate"] is None
        assert data["summary"]["failure_rate"] is None
        assert data["daily_trends"] == []

        # 2. Empty requirement coverage

        response = client.get(
            "/api/projects/1/analytics/requirement-coverage"
        )

        assert response.status_code == 200

        data = response.json()

        assert data["summary"]["total_requirements"] == 0
        assert data["summary"]["total_criteria"] == 0
        assert data["summary"]["total_test_cases"] == 0
        assert data["summary"]["linked_coverage_percent"] is None
        assert data["summary"]["approved_coverage_percent"] is None
        assert data["requirements"] == []

        # 3. Empty failure hotspots

        response = client.get(
            "/api/projects/1/analytics/failure-hotspots"
        )

        assert response.status_code == 200

        data = response.json()

        assert data["total_hotspots"] == 0
        assert data["failure_hotspots"] == []

        # 4. Empty consolidated health report

        response = client.get(
            "/api/projects/1/analytics/health-report"
        )

        assert response.status_code == 200

        data = response.json()

        assert data["overall_status"] == "in_progress"

        assert data["requirement_coverage"]["total_criteria"] == 0
        assert data["requirement_coverage"]["approved_coverage_percent"] is None

        assert data["test_case_review"]["total_test_cases"] == 0
        assert data["test_case_review"]["approval_rate"] is None

        assert data["execution_analytics"]["total_test_results"] == 0
        assert data["execution_analytics"]["success_rate"] is None
        assert data["execution_analytics"]["failure_rate"] is None

        assert data["failure_hotspots"] == []

        # 5. Invalid project ID must return 404

        endpoints = [
            "/overview",
            "/requirement-coverage",
            "/failure-hotspots",
            "/health-report",
            "/health-report/pdf"
        ]

        for endpoint in endpoints:

            response = client.get(
                f"/api/projects/999/analytics{endpoint}"
            )

            assert response.status_code == 404, (
                f"{endpoint} returned {response.status_code}: "
                f"{response.text}"
            )
def test_analytics_project_with_requirement_but_no_criteria(
        
    monkeypatch, tmp_path
):
    import sqlite3

    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.routers import execution_analytics as analytics_router

    db_path = tmp_path / "requirement_without_criteria.db"

    with sqlite3.connect(db_path) as conn:
        conn.executescript("""
            CREATE TABLE projects (
                id INTEGER PRIMARY KEY,
                name TEXT,
                application_url TEXT,
                environment TEXT
            );

            CREATE TABLE extracted_requirements (
                id INTEGER PRIMARY KEY,
                project_id INTEGER,
                requirement_key TEXT,
                title TEXT,
                review_status TEXT
            );

            CREATE TABLE acceptance_criteria (
                id INTEGER PRIMARY KEY,
                requirement_id INTEGER,
                criterion_key TEXT,
                description TEXT
            );

            CREATE TABLE test_cases (
                id INTEGER PRIMARY KEY,
                project_id INTEGER,
                requirement_id INTEGER,
                title TEXT,
                review_status TEXT,
                acceptance_criterion_id INTEGER
            );

            CREATE TABLE test_executions (
                id INTEGER PRIMARY KEY,
                project_id INTEGER,
                execution_name TEXT,
                application_url TEXT,
                status TEXT,
                started_at TEXT,
                completed_at TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE execution_results (
                id INTEGER PRIMARY KEY,
                execution_id INTEGER,
                test_case_id INTEGER,
                status TEXT,
                error_message TEXT,
                duration_ms INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            INSERT INTO projects (
                id, name, application_url, environment
            )
            VALUES (
                1,
                'Requirement Without Criteria',
                'https://example.com',
                'QA'
            );

            INSERT INTO extracted_requirements (
                id, project_id, requirement_key, title, review_status
            )
            VALUES (
                1, 1, 'REQ-001',
                'User Login Requirement',
                'approved'
            );
        """)

    def test_connection():
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    monkeypatch.setattr(
        analytics_router,
        "get_connection",
        test_connection
    )

    client = TestClient(app)

    # 1. Requirement coverage
    coverage_response = client.get(
        "/api/projects/1/analytics/requirement-coverage"
    )

    assert coverage_response.status_code == 200

    coverage = coverage_response.json()
    summary = coverage["summary"]

    assert summary["total_requirements"] == 1
    assert summary["total_criteria"] == 0
    assert summary["total_test_cases"] == 0

    assert summary["linked_coverage_percent"] is None
    assert summary["approved_coverage_percent"] is None

    assert len(coverage["requirements"]) == 1

    # 2. Project health report
    health_response = client.get(
        "/api/projects/1/analytics/health-report"
    )

    assert health_response.status_code == 200

    health = health_response.json()
    print("\nHEALTH REPORT RESPONSE:")
    print(health)

    assert health["overall_status"] == "in_progress"

    # Requirement coverage
    assert (
        health["requirement_coverage"]["total_criteria"]
        == 0
    )

    assert (
        health["requirement_coverage"]["approved_coverage_percent"]
        is None
    )

    # Test-case review
    assert (
        health["test_case_review"]["total_test_cases"]
        == 0
    )

    assert (
        health["test_case_review"]["approval_rate"]
        is None
    )

    # Execution analytics
    assert (
        health["execution_analytics"]["total_test_results"]
        == 0
    )

    assert (
        health["execution_analytics"]["success_rate"]
        is None
    )

    assert (
        health["execution_analytics"]["failure_rate"]
        is None
    )

    # Health indicators
    indicators = health["health_indicators"]

    assert indicators[0]["status"] == "not_assessed"
    assert indicators[1]["status"] == "no_test_cases"
    assert indicators[2]["status"] == "no_execution_data"

    # 3. PDF report should also work
    pdf_response = client.get(
        "/api/projects/1/analytics/health-report/pdf"
    )

    assert pdf_response.status_code == 200
    assert pdf_response.content.startswith(b"%PDF-")