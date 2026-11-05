
import ast
import json
import re
from pathlib import Path
from collections import defaultdict


EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "node_modules",
    "__pycache__", ".pytest_cache", "dist", "build",
    "coverage", "test-results", "playwright-report"
}

SOURCE_EXTENSIONS = {".py", ".jsx", ".js", ".ts", ".tsx"}
MAX_FILES = 5000
MAX_FILE_SIZE = 2 * 1024 * 1024


class ProjectKnowledgeGraph:

    def __init__(self, project_path):
        self.root = Path(project_path).expanduser().resolve(strict=True)

        if not self.root.is_dir():
            raise ValueError("Project path must be a directory.")

        self.nodes = {}
        self.edges = []
        self.warnings = []
        self.python_files = {}
        self.api_routes = defaultdict(list)
        self.scanned_files = 0

    def add_node(self, node_id, node_type, name, **metadata):
        if node_id not in self.nodes:
            self.nodes[node_id] = {
                "id": node_id,
                "type": node_type,
                "name": name,
                **metadata
            }

    def add_edge(self, source, target, relationship, evidence):
        edge = {
            "source": source,
            "target": target,
            "relationship": relationship,
            "evidence": evidence
        }

        if edge not in self.edges:
            self.edges.append(edge)

    def relative_path(self, path):
        return path.relative_to(self.root).as_posix()

    def discover_files(self):
        files = []

        for current, dirs, filenames in __import__("os").walk(
            self.root, topdown=True, followlinks=False
        ):
            current_path = Path(current)

            dirs[:] = [
                name for name in dirs
                if name not in EXCLUDED_DIRS
                and not (current_path / name).is_symlink()
            ]

            for filename in filenames:
                path = current_path / filename

                if path.is_symlink():
                    continue

                # Exclude backup files from Knowledge Graph analysis.
                lower_name = path.name.lower()

                if (
                    "backup" in path.stem.lower()
                    or path.suffix.lower() in {".bak", ".old"}
                ):
                    continue

                if path.suffix.lower() not in SOURCE_EXTENSIONS:
                    continue

                if self.scanned_files >= MAX_FILES:
                    self.warnings.append("Maximum file scan limit reached.")
                    return files

                try:
                    if path.stat().st_size > MAX_FILE_SIZE:
                        continue
                except OSError:
                    continue

                files.append(path)
                self.scanned_files += 1

        return sorted(files)

    def discover_python_modules(self, files):
        for path in files:
            if path.suffix != ".py":
                continue

            relative = self.relative_path(path)
            module_name = relative[:-3].replace("/", ".")

            if module_name.endswith(".__init__"):
                module_name = module_name[:-9]

            self.python_files[module_name] = path

            node_id = f"python:{module_name}"

            self.add_node(
                node_id,
                "python_module",
                module_name,
                path=relative
            )

    def resolve_local_import(self, module_name):
        if module_name in self.python_files:
            return module_name

        parts = module_name.split(".")

        for index in range(len(parts) - 1, 0, -1):
            candidate = ".".join(parts[:index])

            if candidate in self.python_files:
                return candidate

        return None

    def analyze_python_imports(self):
        for module_name, path in self.python_files.items():
            source_id = f"python:{module_name}"

            try:
                source = path.read_text(
                    encoding="utf-8",
                    errors="replace"
                )
                tree = ast.parse(source, filename=str(path))

            except (SyntaxError, OSError) as exc:
                self.warnings.append(
                    f"Could not parse {self.relative_path(path)}: "
                    f"{type(exc).__name__}"
                )
                continue

            for item in ast.walk(tree):
                imported_modules = []

                if isinstance(item, ast.Import):
                    imported_modules = [
                        alias.name for alias in item.names
                    ]

                elif isinstance(item, ast.ImportFrom):
                    base = item.module or ""

                    if item.level:
                        current_package = module_name.split(".")[:-1]
                        if module_name.endswith(".__init__"):
                            current_package = module_name.split(".")[:-1]

                        remove_count = max(item.level - 1, 0)

                        if remove_count:
                            current_package = current_package[:-remove_count]

                        base = ".".join(current_package + ([base] if base else []))
                    imported_modules = [base] if base else []

                for imported in imported_modules:
                    local_module = self.resolve_local_import(imported)

                    if not local_module or local_module == module_name:
                        continue

                    target_id = f"python:{local_module}"

                    self.add_edge(
                        source_id,
                        target_id,
                        "imports",
                        {
                            "file": self.relative_path(path),
                            "line": getattr(item, "lineno", None),
                            "import": imported
                        }
                    )

    def analyze_fastapi_routes(self):
        for module_name, path in self.python_files.items():
            try:
                source = path.read_text(
                    encoding="utf-8",
                    errors="replace"
                )
                tree = ast.parse(source, filename=str(path))

            except (SyntaxError, OSError):
                continue

            module_id = f"python:{module_name}"
                        # Detect APIRouter prefix declared in this module.
            router_prefix = ""

            for statement in tree.body:
                if isinstance(statement, (ast.Assign, ast.AnnAssign)):
                    value = statement.value
                else:
                    continue

                if (
                    isinstance(value, ast.Call)
                    and isinstance(value.func, ast.Name)
                    and value.func.id == "APIRouter"
                ):
                    for keyword in value.keywords:
                        if keyword.arg == "prefix":
                            try:
                                router_prefix = ast.literal_eval(
                                    keyword.value
                                )
                            except (ValueError, TypeError):
                                router_prefix = ""
                            break

                    break

            for item in ast.walk(tree):
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue

                for decorator in item.decorator_list:
                    if not isinstance(decorator, ast.Call):
                        continue

                    function = decorator.func

                    if not isinstance(function, ast.Attribute):
                        continue

                    if function.attr.lower() not in {
                        "get", "post", "put", "delete", "patch"
                    }:
                        continue

                    if not isinstance(function.value, ast.Name):
                        continue

                    if function.value.id not in {"app", "router"}:
                        continue

                    if not decorator.args:
                        continue

                    try:
                        route_path = ast.literal_eval(decorator.args[0])
                    except (ValueError, TypeError):
                        continue

                    if not isinstance(route_path, str):
                        continue

                    method = function.attr.upper()

                    route_id = f"api:{method}:{route_path}"

                    self.add_node(
                        route_id,
                        "api_endpoint",
                        f"{method} {route_path}",
                        method=method,
                        path=route_path
                    )

                    self.add_edge(
                        module_id,
                        route_id,
                        "defines_route",
                        {
                            "file": self.relative_path(path),
                            "line": item.lineno,
                            "handler": item.name
                        }
                    )

                    self.api_routes[route_path].append({
                        "method": method,
                        "route_id": route_id,
                        "module": module_name
                    })

    
    
    def analyze_frontend_api_calls(self, files):
        api_pattern = re.compile(
            r"(/api/[A-Za-z0-9_./{}:$-]+)"
        )

        matched_relationships = {}

        supported_methods = {
            "GET", "POST", "PUT", "PATCH",
            "DELETE", "HEAD", "OPTIONS"
        }

        for path in files:
            if path.suffix.lower() not in {
                ".jsx", ".js", ".ts", ".tsx"
            }:
                continue

            relative = self.relative_path(path)
            component_id = f"frontend:{relative}"

            self.add_node(
                component_id,
                "frontend_component",
                path.name,
                path=relative
            )

            try:
                source = path.read_text(
                    encoding="utf-8",
                    errors="replace"
                )
            except OSError:
                self.warnings.append(
                    f"Could not read frontend file: {relative}"
                )
                continue

            for match in api_pattern.finditer(source):
                raw_endpoint = match.group(1)
                endpoint = raw_endpoint.split("?")[0]

                endpoint = re.sub(
                    r"\$\{[^}]+\}",
                    "{parameter}",
                    endpoint
                )

                frontend_api_id = f"frontend_api:{endpoint}"

                line_number = (
                    source.count("\n", 0, match.start()) + 1
                )

                self.add_node(
                    frontend_api_id,
                    "frontend_api_reference",
                    endpoint,
                    path=relative
                )

                self.add_edge(
                    component_id,
                    frontend_api_id,
                    "calls_api",
                    {
                        "file": relative,
                        "line": line_number,
                        "confidence": "observed_string"
                    }
                )

                method = None

                before_url = source[
                    max(0, match.start() - 500):match.start()
                ]

                after_url = source[
                    match.end():match.end() + 1200
                ]

                # Axios-style method detection.
                axios_matches = list(re.finditer(
                    r"\b(?:axios|api|client|http)\s*\.\s*"
                    r"(get|post|put|patch|delete|head|options)"
                    r"\s*\(",
                    before_url,
                    re.IGNORECASE
                ))

                if axios_matches:
                    method = axios_matches[-1].group(1).upper()

                # Fetch-style method detection.
                if method is None:
                    fetch_matches = list(re.finditer(
                        r"\bfetch\s*\(",
                        before_url,
                        re.IGNORECASE
                    ))

                    if fetch_matches:
                        # Limit inspection to the current fetch call.
                        call_tail = re.split(
                            r"\)\s*;",
                            after_url,
                            maxsplit=1
                        )[0]

                        method_property = re.search(
                            r"\bmethod\s*:\s*"
                            r"(['\"])(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)"
                            r"\1",
                            call_tail,
                            re.IGNORECASE
                        )

                        if method_property:
                            method = method_property.group(2).upper()

                        elif re.search(
                            r"\bmethod\s*:",
                            call_tail,
                            re.IGNORECASE
                        ):
                            # Dynamic method value: do not guess.
                            method = None

                        else:
                            # Fetch defaults to GET when method is omitted.
                            method = "GET"

                                # Detect fetch method through a URL variable.
                if method is None:
                    prefix = source[:match.start()]

                    declarations = list(re.finditer(
                        r"\b(?:const|let|var)\s+"
                        r"([A-Za-z_$][\w$]*)\s*=",
                        prefix
                    ))

                    if declarations:
                        declaration = declarations[-1]
                        variable_name = declaration.group(1)

                        assignment_context = source[
                            declaration.start():match.start()
                        ]

                        # Confirm the URL belongs to this variable.
                        if ";" not in assignment_context:
                            fetch_pattern = re.compile(
                                r"\bfetch\s*\(\s*"
                                + re.escape(variable_name)
                                + r"\s*,\s*\{",
                                re.IGNORECASE
                            )

                            fetch_calls = list(
                                fetch_pattern.finditer(source)
                            )

                            detected_methods = set()

                            for fetch_call in fetch_calls:
                                options_start = fetch_call.end()
                                options_text = source[
                                    options_start:options_start + 500
                                ]

                                method_property = re.search(
                                    r"\bmethod\s*:\s*"
                                    r"(['\"])(GET|POST|PUT|PATCH|"
                                    r"DELETE|HEAD|OPTIONS)\1",
                                    options_text,
                                    re.IGNORECASE
                                )

                                if method_property:
                                    detected_methods.add(
                                        method_property.group(2).upper()
                                    )

                                elif re.search(
                                    r"\bmethod\s*:",
                                    options_text,
                                    re.IGNORECASE
                                ):
                                    detected_methods.add("UNKNOWN")

                                else:
                                    detected_methods.add("GET")

                            if len(detected_methods) == 1:
                                detected_method = next(
                                    iter(detected_methods)
                                )

                                if detected_method != "UNKNOWN":
                                    method = detected_method
                # Match frontend endpoint with backend routes.
                for route_path, routes in self.api_routes.items():

                    normalized_route = re.sub(
                        r"\{[^}]+\}",
                        "{parameter}",
                        route_path
                    )

                    if normalized_route != endpoint:
                        continue

                    for route in routes:
                        backend_method = route.get(
                            "method", ""
                        ).upper()

                        if method and backend_method:
                            if method != backend_method:
                                continue

                            confidence = "path_and_method_match"
                            method_status = "matched"

                        else:
                            confidence = "ambiguous_path_only"
                            method_status = "unknown"

                        route_id = route["route_id"]

                        # Keep different HTTP methods separate.
                        relationship_key = (
                            frontend_api_id,
                            route_id,
                            method or "UNKNOWN"
                        )

                        if relationship_key not in matched_relationships:
                            matched_relationships[relationship_key] = {
                                "frontend_files": set(),
                                "frontend_lines": set(),
                                "backend_module": route["module"],
                                "method": method,
                                "backend_method": backend_method,
                                "method_status": method_status,
                                "confidence": confidence
                            }

                        evidence = matched_relationships[
                            relationship_key
                        ]

                        evidence["frontend_files"].add(relative)
                        evidence["frontend_lines"].add(line_number)

        # Add aggregated relationships.
        for (
            frontend_api_id,
            route_id,
            detected_method
        ), evidence in matched_relationships.items():

            self.add_edge(
                frontend_api_id,
                route_id,
                "matches_backend_route",
                {
                    "frontend_files": sorted(
                        evidence["frontend_files"]
                    ),
                    "frontend_lines": sorted(
                        evidence["frontend_lines"]
                    ),
                    "backend_module": evidence["backend_module"],
                    "frontend_method": evidence["method"],
                    "backend_method": evidence["backend_method"],
                    "method_status": evidence["method_status"],
                    "confidence": evidence["confidence"]
                }
            )

    
    
    def analyze_project_structure(self):
        folders = {
            "frontend": "frontend",
            "backend": "backend",
            "adapters": "test_adapter",
            "tests": "test_suite"
        }

        for folder, role in folders.items():
            folder_path = self.root / folder

            if folder_path.is_dir():
                node_id = f"layer:{role}"

                self.add_node(
                    node_id,
                    "architecture_layer",
                    role,
                    path=folder
                )

        database = self.root / "backend" / "qa_platform.db"

        if database.is_file():
            self.add_node(
                "database:qa_platform.db",
                "database",
                "qa_platform.db",
                path="backend/qa_platform.db",
                engine="sqlite"
            )

    def build(self):
        files = self.discover_files()

        self.analyze_project_structure()
        self.discover_python_modules(files)
        self.analyze_python_imports()
        self.analyze_fastapi_routes()
        self.analyze_frontend_api_calls(files)

        return {
            "project": self.root.name,
            "analysis_mode": "read_only",
            "scanned_file_count": self.scanned_files,
            "node_count": len(self.nodes),
            "edge_count": len(self.edges),
            "nodes": list(self.nodes.values()),
            "edges": self.edges,
            "warnings": self.warnings,
            "limitations": [
                "Python relationships are inferred from static imports.",
                "Frontend API references are detected from source strings.",
                "Matching frontend and backend routes does not prove runtime connectivity.",
                "Dynamic imports and dynamically constructed URLs may be missed.",
                "Database relationships are not yet inferred from SQL queries."
            ]
        }


def build_project_knowledge_graph(project_path):
    graph = ProjectKnowledgeGraph(project_path)
    return graph.build()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Build a read-only project knowledge graph."
    )

    parser.add_argument("project_path")
    parser.add_argument("--output", default="")

    args = parser.parse_args()

    report = build_project_knowledge_graph(args.project_path)

    output = json.dumps(report, indent=2, ensure_ascii=False)

    if args.output:
        Path(args.output).write_text(
            output,
            encoding="utf-8"
        )
        print(f"Knowledge graph saved to: {args.output}")
    else:
        print(output)
