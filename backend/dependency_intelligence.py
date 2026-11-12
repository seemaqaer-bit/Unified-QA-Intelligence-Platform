import json
import os
from logging import root
import re
from pathlib import Path
from importlib.metadata import PackageNotFoundError, version as metadata_version


MANIFEST_NAMES = {
    "package.json",
    "requirements.txt",
    "pyproject.toml",
    "Pipfile",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "go.mod",
    "Cargo.toml",
}

EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "node_modules",
    "__pycache__", ".pytest_cache", "dist", "build"
}

MAX_MANIFEST_SIZE = 1024 * 1024


def get_node_installed_version(manifest_path, package_name):
    package_json = (
        manifest_path.parent
        / "node_modules"
        / package_name
        / "package.json"
    )

    # Avoid reading package metadata through symbolic links.
    if package_json.is_symlink() or not package_json.is_file():
        return None

    try:
        data = json.loads(
            package_json.read_text(encoding="utf-8")
        )
        return data.get("version")

    except (OSError, json.JSONDecodeError):
        return None

def detect_component_lockfile(manifest_path, component_type):
    if component_type == "nodejs":
        candidates = (
            "package-lock.json",
            "npm-shrinkwrap.json",
            "pnpm-lock.yaml",
            "yarn.lock",
        )
    elif component_type == "python":
        candidates = (
            "uv.lock",
            "poetry.lock",
            "Pipfile.lock",
            "pdm.lock",
        )
    else:
        return None

    for filename in candidates:
        lockfile = manifest_path.parent / filename

        if lockfile.is_file() and not lockfile.is_symlink():
            return filename

    return None

def parse_package_json(path):
    data = json.loads(path.read_text(encoding="utf-8"))

    lock_path = path.with_name("package-lock.json")
    lock_data = {}
    lock_warnings = []

    if lock_path.exists():
        try:
            lock_data = json.loads(
                lock_path.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            lock_warnings.append(
                f"Could not parse package-lock.json: {type(exc).__name__}"
            )

    lock_packages = lock_data.get("packages", {})
    packages = []

    for section in (
        "dependencies",
        "devDependencies",
        "peerDependencies"
    ):
        for name, version in data.get(section, {}).items():

            lock_entry = lock_packages.get(
                f"node_modules/{name}", {}
            )

            resolved_version = lock_entry.get("version")
            installed_version = get_node_installed_version(
                path, name
            )

            packages.append({
                "name": name,
                "version": version,
                "declared_version": version,
                "resolved_version": resolved_version,
                "installed_version": installed_version,
                "installed_version_source": (
                    "node_modules"
                    if installed_version
                    else None
                ),
                "version_source": (
                    "package-lock.json"
                    if resolved_version
                    else "declared_only"
                ),
                "type": section
            })

    return {
        "component_name": data.get("name", path.parent.name),
        "component_type": "nodejs",
        "component_version": data.get("version"),
        "lockfile_available": lock_path.exists(),
        "lockfile_version": lock_data.get("lockfileVersion"),
        "packages": packages,
        "_warnings": lock_warnings
    }

def get_installed_version(package_name):
    try:
        return metadata_version(package_name)
    except PackageNotFoundError:
        return None

def parse_requirements(path):
    packages = []

    content = path.read_text(encoding="utf-8", errors="replace")

    for line in content.splitlines():
        line = line.strip()

        if not line or line.startswith(("#", "-")):
            continue

        match = re.match(
            r"^([A-Za-z0-9_.-]+)\s*(.*)$",
            line
        )

        if match:
            declared_version = match.group(2).strip()
            installed_version = get_installed_version(match.group(1))

            packages.append({
                "name": match.group(1),
                "version": declared_version,
                "declared_version": declared_version,
                "resolved_version": None,
                "installed_version": installed_version,
                "installed_version_source": (
                    "current_python_environment"
                    if installed_version
                    else None
                ),
                "type": "python"
            })

    return {
        "component_name": path.parent.name,
        "component_type": "python",
        "component_version": None,
        "packages": packages
    }


def detect_frameworks(component):
    names = {
        package["name"].lower()
        for package in component["packages"]
    }

    frameworks = []

    rules = {
        "react": {"react", "react-dom"},
        "vite": {"vite"},
        "fastapi": {"fastapi"},
        "playwright": {"@playwright/test", "playwright"},
        "typescript": {"typescript"},
        "uvicorn": {"uvicorn"},
        "pydantic": {"pydantic"},
        "eslint": {"eslint"},
        "django": {"django"},
        "flask": {"flask"},
        "selenium": {"selenium", "selenium-webdriver"}
    }

    for framework, indicators in rules.items():
        if names.intersection(indicators):
            frameworks.append(framework)

    return sorted(frameworks)


def discover_manifests(root):
    manifests = []

    for current, dirs, files in __import__("os").walk(root):
        current_path = Path(current)

        dirs[:] = [
            name for name in dirs
            if name not in EXCLUDED_DIRS
            and not (current_path / name).is_symlink()
        ]

        for filename in files:
            if filename in MANIFEST_NAMES:
                path = current_path / filename

                if path.is_symlink():
                    continue

                manifests.append(path)

    return sorted(manifests)


def detect_project_frameworks(project_path, components, max_files=5000):
    root = Path(project_path).expanduser().resolve(strict=True)

    declared_packages = {
        package.get("name", "").lower()
        for component in components
        for package in component.get("packages", [])
    }

    evidence = []
    detected = set()
    scanned_files = 0
    scan_limit_reached = False
    playwright_config_found = False
    typescript_source_found = False
    playwright_test_files = []

    config_names = {
        "playwright.config.ts",
        "playwright.config.js",
        "playwright.config.mjs",
        "playwright.config.cjs",
    }

    for current, dirs, files in os.walk(root):
        current_path = Path(current)

        dirs[:] = [
            name for name in dirs
            if name not in EXCLUDED_DIRS
            and not (current_path / name).is_symlink()
        ]

        for filename in files:
            file_path = current_path / filename

            if file_path.is_symlink():
                continue

            if scanned_files >= max_files:
                scan_limit_reached = True
                break

            scanned_files += 1
            lower_name = filename.lower()
            relative_path = str(file_path.relative_to(root))

            if lower_name in config_names:
                try:
                    config_content = file_path.read_text(
                        encoding="utf-8",
                        errors="replace"
                    )[:256 * 1024]

                    has_playwright_import = bool(re.search(
                        r"""(?:from\s*|require\s*\(\s*)['"](?:@playwright/test|playwright)['"]""",
                        config_content
                    ))

                    if has_playwright_import:
                        playwright_config_found = True
                        detected.add("playwright")

                        evidence.append({
                            "framework": "playwright",
                            "source": relative_path,
                            "evidence_type": "configuration_file"
                        })

                except OSError:
                    pass

            if (
                lower_name.startswith("tsconfig")
                and lower_name.endswith(".json")
            ):
                typescript_source_found = True
                evidence.append({
                    "framework": "typescript",
                    "source": relative_path,
                    "evidence_type": "typescript_configuration"
                })

            elif lower_name.endswith((".ts", ".tsx")):
                typescript_source_found = True
                evidence.append({
                    "framework": "typescript",
                    "source": relative_path,
                    "evidence_type": "typescript_source"
                })

            if lower_name.endswith((
                ".spec.ts",
                ".test.ts",
                ".spec.js",
                ".test.js",
            )):
                playwright_test_files.append(relative_path)

        if scan_limit_reached:
            break

    if typescript_source_found:
        detected.add("typescript")

    if playwright_config_found:
        for relative_path in playwright_test_files:
            evidence.append({
                "framework": "playwright",
                "source": relative_path,
                "evidence_type": "test_file_pattern"
            })

    dependency_findings = []

    if (
        "playwright" in detected
        and not declared_packages.intersection({
            "@playwright/test",
            "playwright",
        })
    ):
        dependency_findings.append({
            "framework": "playwright",
            "severity": "warning",
            "finding": "dependency_not_declared",
            "expected_packages": [
                "@playwright/test",
                "playwright",
            ],
            "message": (
                "Playwright configuration was detected, but "
                "no Playwright dependency is declared in "
                "the discovered dependency manifests."
            ),
        })

    return {
        "detected_frameworks": sorted(detected),
        "framework_evidence": evidence,
        "dependency_findings": dependency_findings,
        "scanned_files": scanned_files,
        "scan_limit_reached": scan_limit_reached,
    }


def check_npm_version_compatibility(declared, resolved):
    """
    Check whether a resolved npm version satisfies a supported
    semver range. Unsupported expressions are not evaluated.
    """
    if not declared or not resolved:
        return "not_evaluated"

    declared = declared.strip()
    resolved = resolved.strip()

    version_pattern = r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$"

    resolved_match = re.fullmatch(version_pattern, resolved)
    if not resolved_match:
        return "not_evaluated"

    resolved_parts = tuple(map(int, resolved_match.groups()))

    if declared.startswith("^"):
        base_match = re.fullmatch(
            version_pattern, declared[1:].strip()
        )
        if not base_match:
            return "not_evaluated"

        base = tuple(map(int, base_match.groups()))

        if resolved_parts < base:
            return "incompatible"

        if base[0] > 0:
            upper = (base[0] + 1, 0, 0)
        elif base[1] > 0:
            upper = (0, base[1] + 1, 0)
        else:
            upper = (0, 0, base[2] + 1)

        return (
            "compatible"
            if resolved_parts < upper
            else "incompatible"
        )

    if declared.startswith("~"):
        base_match = re.fullmatch(
            version_pattern, declared[1:].strip()
        )
        if not base_match:
            return "not_evaluated"

        base = tuple(map(int, base_match.groups()))
        upper = (base[0], base[1] + 1, 0)

        return (
            "compatible"
            if base <= resolved_parts < upper
            else "incompatible"
        )

    if re.fullmatch(version_pattern, declared):
        return (
            "compatible"
            if resolved_parts == tuple(map(int, declared.split(".")))
            else "incompatible"
        )

    return "not_evaluated"


def analyze_version_consistency(components):
    results = []
    mismatch_count = 0
    missing_count = 0
    unavailable_count = 0

    for component in components:
        for package in component.get("packages", []):
            declared = package.get("declared_version")
            resolved = package.get("resolved_version")
            installed = package.get("installed_version")

            status = "unavailable"
            message = "Version comparison is not possible."

            npm_compatibility = "not_applicable"

            if component.get("component_type") == "nodejs":
                npm_compatibility = check_npm_version_compatibility(
                    declared,
                    resolved
                )

            if installed is None and resolved is None:
                unavailable_count += 1

            elif installed is None:
                status = "resolved_only"
                message = "Lockfile version is available; installed version was not checked."

            elif declared and declared.startswith("=="):
                expected = declared[2:].strip()

                if installed == expected:
                    status = "match"
                    message = "Installed version matches the pinned requirement."
                else:
                    status = "mismatch"
                    mismatch_count += 1
                    message = "Installed version differs from the pinned requirement."

            elif resolved is not None:
                if installed == resolved:
                    status = "match"
                    message = "Installed version matches the lockfile."
                else:
                    status = "mismatch"
                    mismatch_count += 1
                    message = "Installed version differs from the lockfile."

            else:
                status = "installed_only"
                message = "Installed version is available; no exact version comparison was performed."

            if status == "unavailable":
                missing_count += 1

            results.append({
                "component": component.get("component_name"),
                "manifest": component.get("manifest"),
                "package": package.get("name"),
                "declared_version": declared,
                "resolved_version": resolved,
                "installed_version": installed,
                "npm_compatibility": npm_compatibility,
                "status": status,
                "message": message
            })

    return {
        "total_packages": len(results),
        "match_count": sum(1 for x in results if x["status"] == "match"),
        "mismatch_count": mismatch_count,
        "missing_count": missing_count,
        "unavailable_count": unavailable_count,
        "results": results
    }

def analyze_dependency_risks(components, version_analysis):
    risk_reports = []

    version_results = version_analysis.get("results", [])

    for component in components:
        component_name = component.get("component_name")
        manifest = component.get("manifest")

        score = 0
        findings = []

        # Check missing dependency lockfile
        if component.get("lockfile_status") == "missing":
            score += 25

            findings.append({
                "category": "missing_lockfile",
                "severity": "medium",
                "message": "No supported dependency lockfile detected.",
                "recommendation": (
                    "Introduce a suitable lockfile to improve "
                    "dependency reproducibility."
                )
            })

        # Check package version consistency
        package_results = [
            item for item in version_results
            if item.get("manifest") == manifest
        ]

        for item in package_results:
            package_name = item.get("package")

            if item.get("status") == "mismatch":
                score += 50

                findings.append({
                    "category": "version_mismatch",
                    "severity": "high",
                    "package": package_name,
                    "message": item.get("message"),
                    "recommendation": (
                        "Review declared, resolved and installed "
                        "versions before updating dependencies."
                    )
                })

            if item.get("npm_compatibility") == "incompatible":
                score += 50

                findings.append({
                    "category": "npm_version_incompatible",
                    "severity": "high",
                    "package": package_name,
                    "message": (
                        "Resolved version does not satisfy "
                        "the declared npm version range."
                    ),
                    "recommendation": (
                        "Review the declared version range and "
                        "the resolved package version."
                    )
                })

            if item.get("status") == "unavailable":
                score += 10

                findings.append({
                    "category": "version_unavailable",
                    "severity": "low",
                    "package": package_name,
                    "message": (
                        "Installed and resolved versions are "
                        "both unavailable."
                    ),
                    "recommendation": (
                        "Check whether the dependency is installed "
                        "or has a valid lockfile entry."
                    )
                })

        score = min(score, 100)

        if score >= 50:
            risk_level = "high"
        elif score >= 20:
            risk_level = "medium"
        elif score > 0:
            risk_level = "low"
        else:
            risk_level = "healthy"

        risk_reports.append({
            "component": component_name,
            "manifest": manifest,
            "risk_score": score,
            "risk_level": risk_level,
            "finding_count": len(findings),
            "findings": findings
        })

    return {
        "component_count": len(risk_reports),
        "high_risk_count": sum(
            1 for item in risk_reports
            if item["risk_level"] == "high"
        ),
        "medium_risk_count": sum(
            1 for item in risk_reports
            if item["risk_level"] == "medium"
        ),
        "low_risk_count": sum(
            1 for item in risk_reports
            if item["risk_level"] == "low"
        ),
        "healthy_count": sum(
            1 for item in risk_reports
            if item["risk_level"] == "healthy"
        ),
        "components": risk_reports
    }


def analyze_dependencies(project_path):
    root = Path(project_path).expanduser().resolve(strict=True)

    if not root.is_dir():
        raise ValueError("Project path must be a directory.")

    components = []
    warnings = []

    for manifest in discover_manifests(root):
        try:
            if manifest.stat().st_size > MAX_MANIFEST_SIZE:
                warnings.append(
                    f"Manifest too large: {manifest.relative_to(root)}"
                )
                continue

            if manifest.name == "package.json":
                component = parse_package_json(manifest)

            elif manifest.name == "requirements.txt":
                component = parse_requirements(manifest)

            else:
                warnings.append(
                    f"Parser not implemented: {manifest.relative_to(root)}"
                )
                continue

            component["manifest"] = str(manifest.relative_to(root))
            component["frameworks"] = detect_frameworks(component)

            component["detected_lockfile"] = detect_component_lockfile(
                    manifest,
                    component.get("component_type")
                )

            component["lockfile_status"] = (
                    "present"
                    if component["detected_lockfile"]
                    else "missing"
                )

            warnings.extend(component.pop("_warnings", []))
            components.append(component)

            

        except Exception as exc:
            warnings.append(
                f"Could not parse {manifest.relative_to(root)}: "
                f"{type(exc).__name__}"
            )

    project_framework_report = detect_project_frameworks(
                root,
                components
            )

    all_frameworks = sorted(
                {
                    framework
                    for component in components
                    for framework in component["frameworks"]
                }
                | set(project_framework_report["detected_frameworks"])
            )
    lockfile_findings = [
        {
            "component": component.get("component_name"),
            "manifest": component.get("manifest"),
            "component_type": component.get("component_type"),
            "status": "missing",
            "message": "No supported dependency lockfile detected."
        }
        for component in components
        if component.get("lockfile_status") == "missing"
    ]

    version_analysis = analyze_version_consistency(components)

    risk_analysis = analyze_dependency_risks(
        components,
        version_analysis
    )

    return {
                "framework_evidence": project_framework_report[
            "framework_evidence"
        ],
        "dependency_findings": project_framework_report[
            "dependency_findings"
        ],
        "framework_scan_limit_reached": project_framework_report[
            "scan_limit_reached"
        ],
        "project_name": root.name,
        "analysis_mode": "read_only",
        "component_count": len(components),
        "components": components,
        "detected_frameworks": all_frameworks,
        "lockfile_findings": lockfile_findings,
        "version_analysis": version_analysis,
        "risk_analysis": risk_analysis,
        "warnings": warnings
    }
