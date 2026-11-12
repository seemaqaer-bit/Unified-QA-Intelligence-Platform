import unittest
from pathlib import Path

from requirement_document_loader import load_requirement_documents, _extract_traceability_ids


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DOC_DIR = PROJECT_ROOT / "doc"



class TestTraceabilityIdExpansion(unittest.TestCase):

    def test_expands_short_numeric_range(self):
        result = _extract_traceability_ids("| FR-001 | US-001 | UQA-TC-001 to 005 |")
        self.assertEqual(result, [
            "FR-001", "US-001",
            "UQA-TC-001", "UQA-TC-002", "UQA-TC-003",
            "UQA-TC-004", "UQA-TC-005"
        ])

    def test_extracts_comma_separated_ids(self):
        result = _extract_traceability_ids("| FR-007 | UQA-TC-013, UQA-TC-020, UQA-TC-026 |")
        self.assertEqual(result, [
            "FR-007", "UQA-TC-013", "UQA-TC-020", "UQA-TC-026"
        ])

    def test_expands_abbreviated_comma_ids(self):
        result = _extract_traceability_ids("| FR-007 | UQA-TC-013, 020, 026 |")
        self.assertEqual(result, [
            "FR-007", "UQA-TC-013", "UQA-TC-020", "UQA-TC-026"
        ])

    def test_expands_multiple_ranges(self):
        result = _extract_traceability_ids("| FR-001 | UQA-TC-001 to 003, UQA-TC-006 to 008 |")
        self.assertEqual(result, [
            "FR-001",
            "UQA-TC-001", "UQA-TC-002", "UQA-TC-003",
            "UQA-TC-006", "UQA-TC-007", "UQA-TC-008"
        ])

    def test_supports_full_ids_at_both_range_ends(self):
        result = _extract_traceability_ids("| UQA-TC-001 to UQA-TC-003 |")
        self.assertEqual(result, [
            "UQA-TC-001", "UQA-TC-002", "UQA-TC-003"
        ])

    def test_removes_duplicate_ids(self):
        result = _extract_traceability_ids("| UQA-TC-001, UQA-TC-001 to 003 |")
        self.assertEqual(result, [
            "UQA-TC-001", "UQA-TC-002", "UQA-TC-003"
        ])

class TestRequirementDocumentLoader(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.result = load_requirement_documents(
            [
                DOC_DIR / "FRD.md",
                DOC_DIR / "Requirment.md",
                DOC_DIR / "Test-Scenarios.md",
            ],
            project_root=PROJECT_ROOT,
        )

        cls.documents = {
            item["document"]["file_name"]: item
            for item in cls.result["documents"]
        }

    def test_all_three_documents_are_loaded(self):
        self.assertEqual(len(self.documents), 3)

    def test_frd_extraction_counts(self):
        summary = self.documents["FRD.md"]["summary"]

        self.assertEqual(summary["total_items"], 88)
        self.assertEqual(summary["total_traceability_rows"], 16)
        self.assertEqual(summary["by_type"]["functional_requirement"], 16)
        self.assertEqual(summary["by_type"]["non_functional_requirement"], 10)
        self.assertEqual(summary["by_type"]["business_rule"], 10)
        self.assertEqual(summary["by_type"]["user_story"], 10)
        self.assertEqual(summary["by_type"]["test_case"], 42)

    def test_requirement_document_extraction_counts(self):
        summary = self.documents["Requirment.md"]["summary"]

        self.assertEqual(summary["total_items"], 85)
        self.assertEqual(summary["total_traceability_rows"], 0)
        self.assertEqual(summary["by_type"]["business_objective"], 7)
        self.assertEqual(summary["by_type"]["functional_requirement"], 50)
        self.assertEqual(summary["by_type"]["non_functional_requirement"], 10)
        self.assertEqual(summary["by_type"]["business_rule"], 10)
        self.assertEqual(summary["by_type"]["user_story"], 8)

    def test_test_scenario_extraction_counts(self):
        summary = self.documents["Test-Scenarios.md"]["summary"]

        self.assertEqual(summary["total_items"], 90)
        self.assertEqual(summary["total_traceability_rows"], 8)
        self.assertEqual(summary["by_type"]["test_case"], 90)

    def test_frd_user_stories_are_extracted(self):
        items = self.documents["FRD.md"]["extracted_items"]

        stories = [
            item for item in items
            if item["item_type"] == "user_story"
        ]

        expected = [f"US-{number:03d}" for number in range(1, 11)]

        self.assertEqual(
            sorted(item["original_id"] for item in stories),
            expected,
        )

        for story in stories:
            self.assertTrue(story["fields"]["body"])
            self.assertIn(
                "US-",
                story["source_evidence"],
            )

    def test_duplicate_fr_ids_remain_document_scoped(self):
        frd_items = self.documents["FRD.md"]["extracted_items"]
        requirement_items = self.documents["Requirment.md"]["extracted_items"]

        frd_fr001 = [
            item for item in frd_items
            if item["item_type"] == "functional_requirement"
            and item["original_id"] == "FR-001"
        ]

        requirement_fr001 = [
            item for item in requirement_items
            if item["item_type"] == "functional_requirement"
            and item["original_id"] == "FR-001"
        ]

        self.assertEqual(len(frd_fr001), 1)
        self.assertEqual(len(requirement_fr001), 1)

        self.assertNotEqual(
            self.documents["FRD.md"]["document"]["path_identity"],
            self.documents["Requirment.md"]["document"]["path_identity"],
        )

    def test_all_integration_test_cases_are_extracted(self):
        items = self.documents["Test-Scenarios.md"]["extracted_items"]

        integration_ids = {
            item["original_id"]
            for item in items
            if item["original_id"].startswith("INT-")
        }

        expected = {
            f"INT-{number:03d}"
            for number in range(1, 9)
        }

        self.assertEqual(integration_ids, expected)

    def test_all_test_scenario_ids_are_present(self):
        items = self.documents["Test-Scenarios.md"]["extracted_items"]

        extracted_ids = {
            item["original_id"]
            for item in items
            if item["item_type"] == "test_case"
        }

        expected = set()

        ranges = {
            "TCM": 10,
            "TFA": 10,
            "FGF": 9,
            "RCI": 7,
            "FTI": 9,
            "TDI": 17,
            "QID": 10,
            "INT": 8,
            "NFT": 10,
        }

        for prefix, count in ranges.items():
            for number in range(1, count + 1):
                expected.add(f"{prefix}-{number:03d}")

        self.assertEqual(extracted_ids, expected)

    def test_traceability_is_separate_from_extracted_items(self):
        frd = self.documents["FRD.md"]
        scenarios = self.documents["Test-Scenarios.md"]

        self.assertEqual(len(frd["traceability_references"]), 16)
        self.assertEqual(len(scenarios["traceability_references"]), 8)

        self.assertFalse(
            any(
                item["item_type"] == "traceability"
                for item in frd["extracted_items"]
            )
        )

    def test_source_line_numbers_are_valid(self):
        for filename, document in self.documents.items():
            source_lines = (
                (DOC_DIR / filename)
                .read_text(encoding="utf-8-sig")
                .splitlines()
            )

            for item in document["extracted_items"]:
                line_number = item["source_line"]

                self.assertGreaterEqual(line_number, 1)
                self.assertLessEqual(line_number, len(source_lines))

                self.assertIn(
                    item["original_id"],
                    source_lines[line_number - 1],
                )

    def test_document_hashes_are_available(self):
        for document in self.documents.values():
            metadata = document["document"]

            self.assertEqual(len(metadata["content_sha256"]), 64)
            self.assertEqual(len(metadata["path_identity"]), 64)

    def test_no_parser_warnings(self):
        for document in self.documents.values():
            self.assertEqual(
                document["warnings"],
                [],
                msg=document["document"]["file_name"],
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)


