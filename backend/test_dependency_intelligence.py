
import json
import tempfile
import unittest
from pathlib import Path

from dependency_intelligence import detect_project_frameworks


class TestProjectFrameworkDetection(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.project = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_file(self, relative_path, content):
        file_path = self.project / relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")
        return file_path

    def test_detects_playwright_from_config_import(self):
        self.write_file(
            "playwright.config.ts",
            "import { defineConfig } from '@playwright/test';"
        )
        self.write_file(
            "src/login.spec.ts",
            "test('login', async () => {});"
        )

        report = detect_project_frameworks(self.project, [])

        self.assertIn("playwright", report["detected_frameworks"])

        evidence_types = {
            item["evidence_type"]
            for item in report["framework_evidence"]
            if item["framework"] == "playwright"
        }

        self.assertIn("configuration_file", evidence_types)
        self.assertIn("test_file_pattern", evidence_types)

    def test_detects_typescript_source(self):
        self.write_file(
            "src/example.ts",
            "const message: string = 'hello';"
        )

        report = detect_project_frameworks(self.project, [])

        self.assertIn("typescript", report["detected_frameworks"])

    def test_reports_missing_playwright_dependency(self):
        self.write_file(
            "playwright.config.ts",
            "import { defineConfig } from '@playwright/test';"
        )

        report = detect_project_frameworks(self.project, [])

        findings = report["dependency_findings"]

        self.assertEqual(len(findings), 1)
        self.assertEqual(
            findings[0]["finding"],
            "dependency_not_declared"
        )

    def test_does_not_report_missing_declared_dependency(self):
        self.write_file(
            "playwright.config.ts",
            "import { defineConfig } from '@playwright/test';"
        )

        components = [{
            "packages": [{
                "name": "@playwright/test"
            }]
        }]

        report = detect_project_frameworks(
            self.project,
            components
        )

        self.assertEqual(report["dependency_findings"], [])

    def test_ignores_node_modules(self):
        self.write_file(
            "node_modules/example/index.ts",
            "const value: string = 'ignored';"
        )

        report = detect_project_frameworks(self.project, [])

        self.assertNotIn("typescript", report["detected_frameworks"])


if __name__ == "__main__":
    unittest.main()

