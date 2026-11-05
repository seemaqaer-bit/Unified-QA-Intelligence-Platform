
import os
from pathlib import Path


EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "node_modules",
    "__pycache__", ".pytest_cache", "dist", "build",
    "coverage", "test-results", "playwright-report"
}

BACKEND_ENTRYPOINTS = {
    "main.py", "app.py", "manage.py"
}

FRONTEND_ENTRYPOINTS = {
    "app.jsx", "app.tsx", "main.jsx", "main.tsx",
    "index.jsx", "index.tsx"
}

TEST_CONFIGS = {
    "playwright.config.ts",
    "playwright.config.js",
    "pytest.ini",
    "tox.ini",
    "jest.config.js",
    "vitest.config.js"
}


def analyze_architecture(project_path, max_files=5000):
    root = Path(project_path).expanduser().resolve(strict=True)

    if not root.is_dir():
        raise ValueError("Project path must be a directory.")

    evidence = {
            "backend": [],
            "frontend": [],
            "adapter": [],
            "test_adapter": [],
            "infrastructure": []
    }

    warnings = []
    scanned_files = 0

    for current, dirnames, filenames in os.walk(
        root, topdown=True, followlinks=False
    ):
        current_path = Path(current)

        dirnames[:] = [
            name for name in dirnames
            if name not in EXCLUDED_DIRS
            and not (current_path / name).is_symlink()
        ]

        for filename in filenames:
            file_path = current_path / filename

            if file_path.is_symlink():
                continue

            if scanned_files >= max_files:
                warnings.append("Maximum architecture scan limit reached.")
                break

            scanned_files += 1

            relative_path = file_path.relative_to(root).as_posix()
            lower_path = relative_path.lower()
            lower_name = filename.lower()

            if (
                lower_name in BACKEND_ENTRYPOINTS
                and (
                    lower_path.startswith("backend/")
                    or lower_path.startswith("app/")
                    or lower_path.startswith("src/")
                )
            ):
                evidence["backend"].append(relative_path)

            if (
                lower_name in FRONTEND_ENTRYPOINTS
                and (
                    lower_path.startswith("frontend/")
                    or "/src/" in lower_path
                )
            ):
                evidence["frontend"].append(relative_path)

            if (
                lower_name in TEST_CONFIGS
                or (
                    "playwright" in lower_path
                    and lower_name.endswith((".spec.ts", ".test.ts"))
                )
            ):
                evidence["test_adapter"].append(relative_path)
            if (
                    lower_path.startswith("adapters/")
                    and lower_path.count("/") == 1
                    and lower_name in {"package.json", "requirements.txt"}
                ):
                    evidence["adapter"].append(relative_path)
            if lower_name in {
                "dockerfile",
                "docker-compose.yml",
                "docker-compose.yaml",
                "nginx.conf"
            }:
                evidence["infrastructure"].append(relative_path)

        if scanned_files >= max_files:
            break

    components = []

    for layer, files in evidence.items():
        if files:
            components.append({
                "layer": layer,
                "detected": True,
                "evidence_files": sorted(files),
                "evidence_count": len(files)
            })
        else:
            components.append({
                "layer": layer,
                "detected": False,
                "evidence_files": [],
                "evidence_count": 0
            })

    detected_layers = [
        item["layer"]
        for item in components
        if item["detected"]
    ]

    return {
        "project_name": root.name,
        "analysis_mode": "read_only",
        "scanned_file_count": scanned_files,
        "detected_architecture_layers": detected_layers,
        "components": components,
        "warnings": warnings,
        "analysis_note": (
            "Layers are inferred using file paths and known filenames. "
            "This is static structural analysis, not full code analysis."
        )
    }
