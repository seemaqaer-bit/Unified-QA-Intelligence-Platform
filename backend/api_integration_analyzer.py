
import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def normalize_path(path):
    """Normalize API paths for comparison."""
    if not isinstance(path, str):
        return ""

    if path != "/":
        path = path.rstrip("/")

    return path or "/"


def build_api_integration_report(knowledge_graph):
    nodes = knowledge_graph.get("nodes", [])
    edges = knowledge_graph.get("edges", [])

    node_map = {
        node.get("id"): node
        for node in nodes
        if node.get("id")
    }

    frontend_refs = {
        node["id"]: node
        for node in nodes
        if node.get("type") == "frontend_api_reference"
    }

    backend_routes = {
        node["id"]: node
        for node in nodes
        if node.get("type") == "api_endpoint"
    }

    calls_by_ref = defaultdict(list)
    matches_by_ref = defaultdict(list)
    matched_backend_ids = set()

    for edge in edges:
        relationship = edge.get("relationship")
        evidence = edge.get("evidence", {})

        if relationship == "calls_api":
            calls_by_ref[edge.get("target")].append({
                "frontend_component": edge.get("source"),
                "file": evidence.get("file"),
                "line": evidence.get("line"),
                "confidence": evidence.get("confidence")
            })

        elif relationship == "matches_backend_route":
            source = edge.get("source")
            target = edge.get("target")

            matches_by_ref[source].append(edge)

            if target in backend_routes:
                matched_backend_ids.add(target)

    findings = []

    # --------------------------------------------------
    # 1. Validate existing frontend-backend relationships
    # --------------------------------------------------

    for frontend_id, matched_edges in matches_by_ref.items():
        for edge in matched_edges:
            evidence = edge.get("evidence", {})

            frontend_method = evidence.get("frontend_method")
            backend_method = evidence.get("backend_method")

            if (
                frontend_method
                and backend_method
                and frontend_method.upper() != backend_method.upper()
            ):
                findings.append({
                    "type": "method_mismatch",
                    "severity": "high",
                    "status": "confirmed",
                    "frontend_reference": frontend_id,
                    "backend_route": edge.get("target"),
                    "frontend_method": frontend_method,
                    "backend_method": backend_method,
                    "evidence": evidence
                })

            elif evidence.get("method_status") != "matched":
                findings.append({
                    "type": "method_verification_required",
                    "severity": "medium",
                    "status": "unverified",
                    "frontend_reference": frontend_id,
                    "backend_route": edge.get("target"),
                    "evidence": evidence
                })

    # --------------------------------------------------
    # 2. Identify frontend references without a match
    # --------------------------------------------------

    routes_by_path = defaultdict(list)

    for route_id, route in backend_routes.items():
        path = normalize_path(route.get("path"))

        if path:
            routes_by_path[path].append({
                "id": route_id,
                "method": route.get("method")
            })

    for frontend_id, frontend in frontend_refs.items():
        if matches_by_ref.get(frontend_id):
            continue

        frontend_path = normalize_path(frontend.get("name"))
        source_evidence = calls_by_ref.get(frontend_id, [])

        possible_routes = routes_by_path.get(frontend_path, [])

        if not source_evidence:
            finding_type = "orphan_frontend_reference"
            severity = "low"
            status = "needs_review"

        elif possible_routes:
            finding_type = "method_or_mapping_verification_required"
            severity = "medium"
            status = "unverified"

        else:
            finding_type = "frontend_reference_without_backend_route"
            severity = "high"
            status = "unmatched"

        findings.append({
            "type": finding_type,
            "severity": severity,
            "status": status,
            "frontend_reference": frontend_id,
            "frontend_path": frontend_path,
            "source_evidence": source_evidence,
            "possible_backend_routes": possible_routes,
            "note": (
                "Frontend HTTP method is not available in calls_api "
                "evidence. Manual verification may be required."
            )
        })

    # --------------------------------------------------
    # 3. Identify backend routes without frontend mapping
    # --------------------------------------------------

    for route_id, route in backend_routes.items():
        if route_id in matched_backend_ids:
            continue

        path = normalize_path(route.get("path"))

        if not path:
            findings.append({
                "type": "invalid_or_empty_backend_route",
                "severity": "high",
                "status": "needs_review",
                "backend_route": route_id,
                "route": route
            })
            continue

        findings.append({
            "type": "no_frontend_reference",
            "severity": "info",
            "status": "unmapped",
            "backend_route": route_id,
            "method": route.get("method"),
            "path": path,
            "note": (
                "No frontend mapping was found. This does not prove "
                "that the backend route is unused; external clients "
                "or other services may consume it."
            )
        })

    # --------------------------------------------------
    # 4. Summary
    # --------------------------------------------------

    finding_counts = defaultdict(int)

    for finding in findings:
        finding_counts[finding["type"]] += 1

    return {
        "report_name": "API Integration Analysis",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "Knowledge Graph report",
        "summary": {
            "frontend_api_references": len(frontend_refs),
            "backend_api_routes": len(backend_routes),
            "matched_frontend_references": len(matches_by_ref),
            "matched_backend_routes": len(matched_backend_ids),
            "frontend_references_without_match": sum(
                1 for ref_id in frontend_refs
                if not matches_by_ref.get(ref_id)
            ),
            "backend_routes_without_frontend_mapping": sum(
                1 for route_id in backend_routes
                if route_id not in matched_backend_ids
            ),
            "total_findings": len(findings),
            "finding_counts": dict(finding_counts)
        },
        "findings": findings,
        "limitations": [
            "Static analysis does not prove runtime API connectivity.",
            "calls_api evidence currently does not store frontend HTTP methods.",
            "Dynamic API URLs may not be detected.",
            "Backend routes without frontend references may be used by external clients.",
            "A missing mapping does not automatically indicate a defect."
        ]
    }


def main():
    parser = argparse.ArgumentParser(
        description="Analyze frontend and backend API integration gaps."
    )

    parser.add_argument(
        "input",
        help="Path to Knowledge Graph JSON report"
    )

    parser.add_argument(
        "--output",
        default="api_integration_report.json",
        help="Output JSON report path"
    )

    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    if not input_path.exists():
        raise FileNotFoundError(
            f"Knowledge Graph report not found: {input_path}"
        )

    with input_path.open("r", encoding="utf-8") as file:
        knowledge_graph = json.load(file)

    report = build_api_integration_report(knowledge_graph)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print("API Integration Analysis completed.")
    print(f"Frontend references: {report['summary']['frontend_api_references']}")
    print(f"Backend routes: {report['summary']['backend_api_routes']}")
    print(f"Total findings: {report['summary']['total_findings']}")
    print(f"Report saved to: {output_path}")


if __name__ == "__main__":
    main()
