
"""
Change Impact Intelligence

Identifies potentially affected Python modules and API endpoints
using the existing Project Knowledge Graph.

Analysis is static and read-only. It does not prove runtime impact.
"""

from collections import defaultdict, deque


def normalize_path(path):
    """Normalize a project-relative file path."""
    if not isinstance(path, str):
        return ""

    return path.replace("\\", "/").strip("/").casefold()


def normalize_changed_files(changed_files):
    """
    Accept changed file paths as strings or dictionaries.

    Examples:
        ["backend/main.py"]
        [{"path": "backend/main.py"}]
    """
    normalized = set()

    for item in changed_files or []:
        if isinstance(item, dict):
            path = item.get("path")
        else:
            path = item

        path = normalize_path(path)

        if path:
            normalized.add(path)

    return sorted(normalized)


def find_changed_nodes(nodes, changed_files):
    """Find Knowledge Graph nodes matching changed file paths."""
    changed_paths = set(changed_files)
    matched_nodes = []

    for node in nodes:
        if not isinstance(node, dict):
            continue

        node_path = normalize_path(node.get("path"))

        if node_path and node_path in changed_paths:
            matched_nodes.append(node)

    return matched_nodes


def find_affected_modules(nodes, edges, changed_nodes):
    """
    Find directly changed Python modules and their reverse importers.

    If A imports B and B changes, A is potentially affected.
    """
    node_map = {
        node.get("id"): node
        for node in nodes
        if isinstance(node, dict) and node.get("id")
    }

    reverse_imports = defaultdict(list)

    for edge in edges:
        if not isinstance(edge, dict):
            continue

        if edge.get("relationship") != "imports":
            continue

        source = edge.get("source")
        target = edge.get("target")

        if source and target:
            reverse_imports[target].append(source)

    affected_ids = set()
    direct_ids = set()

    queue = deque()

    for node in changed_nodes:
        node_id = node.get("id")

        if not node_id:
            continue

        if node.get("type") == "python_module":
            direct_ids.add(node_id)
            affected_ids.add(node_id)
            queue.append(node_id)

    visited = set()

    while queue:
        current_id = queue.popleft()

        if current_id in visited:
            continue

        visited.add(current_id)

        for importer_id in reverse_imports.get(current_id, []):
            importer = node_map.get(importer_id)

            if not importer:
                continue

            if importer.get("type") != "python_module":
                continue

            if importer_id not in affected_ids:
                affected_ids.add(importer_id)
                queue.append(importer_id)

    affected_modules = []

    for node_id in sorted(affected_ids):
        node = node_map.get(node_id)

        if node:
            affected_modules.append({
                "id": node_id,
                "name": node.get("name"),
                "path": node.get("path"),
                "impact_type": (
                    "direct"
                    if node_id in direct_ids
                    else "dependency"
                )
            })

    return affected_modules, affected_ids


def find_affected_apis(nodes, edges, affected_module_ids, changed_nodes):
    """
    Find API endpoints defined by affected backend modules.

    Also follows:
        changed frontend component
        -> calls_api
        -> frontend API reference
        -> matches_backend_route
        -> backend API endpoint
    """
    node_map = {
        node.get("id"): node
        for node in nodes
        if isinstance(node, dict) and node.get("id")
    }

    api_findings = {}

    # APIs defined by affected backend modules.
    for edge in edges:
        if not isinstance(edge, dict):
            continue

        if edge.get("relationship") != "defines_route":
            continue

        if edge.get("source") not in affected_module_ids:
            continue

        target_id = edge.get("target")
        target = node_map.get(target_id)

        if not target or target.get("type") != "api_endpoint":
            continue

        api_findings[target_id] = {
            "id": target_id,
            "name": target.get("name"),
            "method": target.get("method"),
            "path": target.get("path"),
            "impact_type": "backend_module_dependency",
            "evidence": edge.get("evidence", {})
        }

    # APIs referenced by directly changed frontend components.
    changed_node_ids = {
        node.get("id")
        for node in changed_nodes
        if node.get("id")
    }

    changed_api_references = set()

    for edge in edges:
        if (
            edge.get("relationship") == "calls_api"
            and edge.get("source") in changed_node_ids
        ):
            changed_api_references.add(edge.get("target"))

    # Resolve frontend references to backend endpoints.
    for edge in edges:
        if edge.get("relationship") != "matches_backend_route":
            continue

        if edge.get("source") not in changed_api_references:
            continue

        target_id = edge.get("target")
        target = node_map.get(target_id)

        if not target or target.get("type") != "api_endpoint":
            continue

        api_findings[target_id] = {
            "id": target_id,
            "name": target.get("name"),
            "method": target.get("method"),
            "path": target.get("path"),
            "impact_type": "frontend_api_dependency",
            "evidence": edge.get("evidence", {})
        }

    return [
        api_findings[key]
        for key in sorted(api_findings)
    ]


def calculate_impact_score(
    direct_matches,
    affected_modules,
    affected_apis
):
    """
    Calculate a preliminary static impact score.

    This is a prioritization heuristic, not a probability.
    """
    if not direct_matches:
        return {
            "score": 0,
            "level": "unknown",
            "reason": "No changed file matched a Knowledge Graph node."
        }

    direct_count = len(direct_matches)
    module_count = len(affected_modules)
    api_count = len(affected_apis)

    score = (
        30
        + min(max(direct_count - 1, 0) * 10, 20)
        + min(max(module_count - direct_count, 0) * 10, 30)
        + min(api_count * 5, 20)
    )

    score = min(score, 100)

    if score >= 70:
        level = "high"
    elif score >= 35:
        level = "medium"
    else:
        level = "low"

    return {
        "score": score,
        "level": level,
        "reason": (
            f"{direct_count} directly matched node(s), "
            f"{module_count} affected module(s), "
            f"{api_count} affected API endpoint(s)."
        )
    }


def analyze_change_impact(knowledge_graph, changed_files):
    """
    Main entry point.

    Parameters:
        knowledge_graph: Output of build_project_knowledge_graph().
        changed_files: List of changed project-relative file paths.

    Returns:
        Structured Change Impact Intelligence report.
    """
    if not isinstance(knowledge_graph, dict):
        raise ValueError("Knowledge graph must be a dictionary.")

    if not isinstance(changed_files, (list, tuple, set)):
        raise ValueError("Changed files must be a list, tuple or set.")

    nodes = knowledge_graph.get("nodes", [])
    edges = knowledge_graph.get("edges", [])

    if not isinstance(nodes, list):
        raise ValueError("Knowledge graph nodes must be a list.")

    if not isinstance(edges, list):
        raise ValueError("Knowledge graph edges must be a list.")

    normalized_files = normalize_changed_files(changed_files)

    changed_nodes = find_changed_nodes(
        nodes,
        normalized_files
    )

    affected_modules, affected_module_ids = find_affected_modules(
        nodes,
        edges,
        changed_nodes
    )

    affected_apis = find_affected_apis(
        nodes,
        edges,
        affected_module_ids,
        changed_nodes
    )

    impact = calculate_impact_score(
        changed_nodes,
        affected_modules,
        affected_apis
    )

    warnings = list(knowledge_graph.get("warnings", []))

    if not changed_nodes:
        warnings.append(
            "No changed file matched a Knowledge Graph node. "
            "Impact analysis may be incomplete."
        )

    return {
        "analysis_type": "change_impact_intelligence",
        "analysis_mode": "static_read_only",
        "project": knowledge_graph.get("project"),
        "summary": {
            "changed_file_count": len(normalized_files),
            "matched_node_count": len(changed_nodes),
            "affected_module_count": len(affected_modules),
            "affected_api_count": len(affected_apis),
            "impact_score": impact["score"],
            "impact_level": impact["level"]
        },
        "changed_files": normalized_files,
        "matched_nodes": [
            {
                "id": node.get("id"),
                "type": node.get("type"),
                "name": node.get("name"),
                "path": node.get("path")
            }
            for node in changed_nodes
        ],
        "affected_modules": affected_modules,
        "affected_apis": affected_apis,
        "affected_requirements": [],
        "recommended_test_cases": [],
        "impact_assessment": impact,
        "warnings": warnings,
        "limitations": [
            "Impact is inferred from static source relationships.",
            "Import relationships do not prove runtime execution.",
            "Dynamic imports may not be detected.",
            "Requirement and test case mapping is not implemented yet.",
            "Impact score is a prioritization heuristic, not a probability."
        ]
    }

