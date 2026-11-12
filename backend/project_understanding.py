from architecture_analyzer import analyze_architecture
from pathlib import Path

from project_scanner import scan_project
from dependency_intelligence import analyze_dependencies
from service_discovery import discover_services


def classify_component(manifest_path):
    """Infer a component role from its manifest location."""
    path = str(manifest_path).replace("\\", "/").lower()

    if path.startswith("frontend/"):
        return "frontend"

    if "playwright-ts" in path:
        return "test_adapter"

    if path.startswith("adapters/"):
        return "adapter"

    if path in {"requirements.txt", "pyproject.toml", "pipfile"}:
        return "backend"

    return "project_component"


def understand_project(project_path, scan_report=None):
    """
    Combine project scanning, dependency analysis,
    and service discovery into one project report.
    This function performs read-only analysis.
    """
    root = Path(project_path).expanduser().resolve(strict=True)

    if not root.is_dir():
        raise ValueError("Project path must be a directory.")

    if scan_report is None:
        scan_report = scan_project(str(root))

    if not isinstance(scan_report, dict):
        raise ValueError("Scan report must be a dictionary.")

    dependency_report = analyze_dependencies(str(root))
    service_report = discover_services(scan_report, dependency_report)
    architecture_report = analyze_architecture(str(root))

    components = []

    for item in dependency_report.get("components", []):
        manifest_path = item.get("manifest", "")

        components.append({
            "name": item.get("component_name", "unknown"),
            "manifest": manifest_path,
            "ecosystem": item.get("component_type", "unknown"),
            "inferred_role": classify_component(manifest_path),
            "frameworks": item.get("frameworks", [])
        })

    architecture_hints = sorted({
        component["inferred_role"]
        for component in components
    })

    return {
        "project_summary": {
            "name": scan_report["project_name"],
            "path": scan_report["project_path"],
            "scan_mode": scan_report["scan_mode"],
            "languages": scan_report["languages"],
            "detected_frameworks": dependency_report.get(
                "detected_frameworks", []
            ),
            "scanned_file_count": scan_report["scanned_file_count"],
            "directory_count": scan_report["directory_count"]
        },
               "architecture_analysis": {
            "inferred_components": components,
            "architecture_hints": architecture_hints,
            "analysis_note": (
                "Architecture hints are inferred from dependency "
                "manifest locations, not a complete architecture audit."
            )
        },

        "dependency_analysis": dependency_report,

        "source_architecture_analysis": architecture_report,
        "service_discovery": service_report,
        "warnings": (
            scan_report.get("warnings", [])
            + dependency_report.get("warnings", [])
        )
    }
