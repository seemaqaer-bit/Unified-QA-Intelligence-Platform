SERVICE_CATALOG = [
    {
        "id": "project_overview",
        "name": "Project Overview",
        "category": "project_intelligence",
        "required_technologies": [],
        "description": "Understand project structure and technology stack.",
        "implementation_status": "available"
    },
    {
        "id": "python_intelligence",
        "name": "Python Code Intelligence",
        "category": "development",
        "required_technologies": ["python"],
        "description": "Analyse Python project structure and code.",
        "implementation_status": "planned"
    },
    {
        "id": "fastapi_api_intelligence",
        "name": "FastAPI API Intelligence",
        "category": "api_engineering",
        "required_technologies": ["fastapi"],
        "description": "Analyse FastAPI routes and API architecture.",
        "implementation_status": "planned"
    },
    {
        "id": "react_intelligence",
        "name": "React Frontend Intelligence",
        "category": "frontend",
        "required_technologies": ["react"],
        "description": "Analyse React components and frontend structure.",
        "implementation_status": "planned"
    },
    {
        "id": "playwright_testing",
        "name": "Playwright Test Intelligence",
        "category": "quality_engineering",
        "required_technologies": ["playwright"],
        "description": "Analyse Playwright test projects and test structure.",
        "implementation_status": "existing_module"
    },
    {
        "id": "typescript_intelligence",
        "name": "TypeScript Intelligence",
        "category": "development",
        "required_technologies": ["typescript"],
        "description": "Analyse TypeScript configuration and source files.",
        "implementation_status": "planned"
    },
    {
    "id": "api_automation",
    "name": "API Automation",
    "category": "quality_engineering",
    "required_technologies": ["fastapi"],
    "description": "API automation module is planned for development.",
    "implementation_status": "planned"
    },
    {
        "id": "test_data_intelligence",
        "name": "Test Data Intelligence",
        "category": "quality_engineering",
        "required_technologies": [],
        "description": "Analyse and validate test data.",
        "implementation_status": "existing_module"
    },
    {
        "id": "failure_intelligence",
        "name": "Failure Intelligence",
        "category": "quality_engineering",
        "required_technologies": [],
        "description": "Analyse test failures and identify failure patterns.",
        "implementation_status": "existing_module"
    },
    {
        "id": "security_review",
        "name": "Security Review",
        "category": "security",
        "required_technologies": [],
        "description": "Review project configuration and security risks.",
        "implementation_status": "planned"
    }
]


def discover_services(scan_report, dependency_report):
    languages = {
        item.lower()
        for item in scan_report.get("languages", [])
    }

    frameworks = {
        item.lower()
        for item in dependency_report.get("detected_frameworks", [])
    }

    technologies = languages | frameworks

    compatible = []
    unavailable = []

    for service in SERVICE_CATALOG:
        required = {
            item.lower()
            for item in service["required_technologies"]
        }

        missing = sorted(required - technologies)

        is_implemented = service["implementation_status"] in {
            "available",
            "existing_module"
        }

        result = {
            **service,
            "compatibility": "compatible" if not missing else "incompatible",
            "missing_prerequisites": missing,
            "can_be_enabled": not missing and is_implemented,
            "availability_status": (
                "ready"
                if not missing and is_implemented
                else "development_required"
            )
        }

        if missing:
            unavailable.append(result)
        else:
            compatible.append(result)

        ready_count = sum(
        1 for service in compatible
        if service["availability_status"] == "ready"
    )

    development_required_count = sum(
        1 for service in compatible
        if service["availability_status"] == "development_required"
    )

    return {
        "project_name": scan_report.get("project_name"),
        "detected_technologies": sorted(technologies),

        "compatible_service_count": len(compatible),
        "unavailable_service_count": len(unavailable),

        "ready_service_count": ready_count,
        "development_required_count": development_required_count,

        "compatible_services": compatible,
        "unavailable_services": unavailable
    }
