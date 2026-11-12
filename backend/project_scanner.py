
import os
import hashlib
from pathlib import Path


EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "node_modules",
    "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", "test-results", "playwright-report",
    "coverage", "htmlcov", "dist", "build", ".idea"
}

SENSITIVE_PREFIXES = (".env",)

SENSITIVE_FILES = {
    "credentials", "secrets.json", "id_rsa", "id_ed25519"
}

LANGUAGE_MAP = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".java": "Java",
    ".cs": "C#",
    ".go": "Go",
    ".rs": "Rust",
    ".php": "PHP",
    ".html": "HTML",
    ".css": "CSS",
    ".sql": "SQL"
}

MANIFESTS = {
    "package.json", "requirements.txt", "pyproject.toml",
    "pom.xml", "build.gradle", "build.gradle.kts",
    "go.mod", "Cargo.toml", "Pipfile"
}


def calculate_file_hash(file_path):
    """Calculate SHA-256 fingerprint without modifying the file."""

    sha256 = hashlib.sha256()

    with open(file_path, "rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            sha256.update(chunk)

    return sha256.hexdigest()


def scan_project(project_path, max_files=5000, max_depth=6):

    root = Path(project_path).expanduser().resolve(strict=True)

    if not root.is_dir():
        raise ValueError("Project path must be a directory.")

    languages = set()
    manifests = set()
    directories = []
    warnings = []
    file_inventory = []

    scanned_files = 0
    skipped_files = 0

    for current, dirnames, filenames in os.walk(
        root,
        topdown=True,
        followlinks=False
    ):

        current_path = Path(current)
        depth = len(current_path.relative_to(root).parts)

        if depth >= max_depth:
            dirnames[:] = []
        else:
            dirnames[:] = [
                name for name in dirnames
                if name not in EXCLUDED_DIRS
                and not (current_path / name).is_symlink()
            ]

        if current_path != root:
            directories.append(
                current_path.relative_to(root).as_posix()
            )

        for filename in filenames:

            file_path = current_path / filename

            if file_path.is_symlink():
                skipped_files += 1
                continue

            if filename.lower().startswith(SENSITIVE_PREFIXES):
                skipped_files += 1
                continue

            if filename.lower() in SENSITIVE_FILES:
                skipped_files += 1
                continue

            if scanned_files >= max_files:
                warnings.append("Maximum file scan limit reached.")
                break

            scanned_files += 1

            relative_path = file_path.relative_to(root).as_posix()

            extension = file_path.suffix.lower()

            if extension in LANGUAGE_MAP:
                languages.add(LANGUAGE_MAP[extension])

            if filename in MANIFESTS:
                manifests.add(filename)

            try:
                file_size = file_path.stat().st_size
                file_hash = calculate_file_hash(file_path)

                file_inventory.append({
                    "path": relative_path,
                    "size_bytes": file_size,
                    "sha256": file_hash
                })

            except OSError as exc:

                warnings.append(
                    f"Could not fingerprint file: {relative_path} "
                    f"({exc.__class__.__name__})"
                )

                file_inventory.append({
                    "path": relative_path,
                    "size_bytes": None,
                    "sha256": None
                })

        if scanned_files >= max_files:
            break

    return {
        "project_name": root.name,
        "project_path": str(root),
        "scan_mode": "read_only",

        "languages": sorted(languages),
        "dependency_manifests": sorted(manifests),

        "directory_count": len(directories),
        "directories": directories[:200],

        "scanned_file_count": scanned_files,
        "skipped_file_count": skipped_files,

        "file_inventory_count": len(file_inventory),
        "file_inventory": file_inventory,

        "warnings": warnings
    }
