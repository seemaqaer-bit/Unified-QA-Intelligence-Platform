
import unittest

from rtm_gap_analyzer import analyze_rtm_gaps


class TestRTMGapAnalyzer(unittest.TestCase):

    def setUp(self):

        self.requirements = [
            {
                "id": 1,
                "requirement_key": "REQ-001",
                "title": "User Login API",
                "description": "User should login using valid credentials",
                "priority": "High"
            },
            {
                "id": 2,
                "requirement_key": "REQ-002",
                "title": "Payment Processing",
                "description": "System processes customer payments",
                "priority": "High"
            },
            {
                "id": 3,
                "requirement_key": "REQ-003",
                "title": "User Profile",
                "description": "System displays user profile details",
                "priority": "Medium"
            }
        ]

        self.acceptance_criteria = [
            {
                "id": 101,
                "requirement_id": 1,
                "criterion_key": "AC-001",
                "description": "Valid login should succeed"
            },
            {
                "id": 102,
                "requirement_id": 1,
                "criterion_key": "AC-002",
                "description": "Invalid password should be rejected"
            }
        ]

        self.test_cases = [
            {
                "id": 201,
                "test_case_key": "TC-001",
                "title": "Verify successful login",
                "steps": "Enter valid username and password",
                "expected_result": "User login successful",
                "scenario_type": "positive"
            },
            {
                "id": 202,
                "test_case_key": "TC-002",
                "title": "Verify payment processing",
                "steps": "Submit payment details",
                "expected_result": "Payment processed successfully",
                "scenario_type": "positive"
            }
        ]

        self.mappings = [
            {
                "requirement_id": 1,
                "acceptance_criteria_id": 101,
                "test_case_id": 201
            },
            {
                "requirement_id": 2,
                "acceptance_criteria_id": None,
                "test_case_id": 202
            }
        ]

    def test_total_requirements(self):

        result = analyze_rtm_gaps(
            self.requirements,
            self.acceptance_criteria,
            self.test_cases,
            self.mappings
        )

        self.assertEqual(
            result["summary"]["total_requirements"], 3
        )

    def test_fully_covered_requirements(self):

        result = analyze_rtm_gaps(
            self.requirements,
            self.acceptance_criteria,
            self.test_cases,
            self.mappings
        )

        self.assertEqual(
            result["summary"]["fully_covered"], 1
        )

    def test_partially_covered_requirements(self):

        result = analyze_rtm_gaps(
            self.requirements,
            self.acceptance_criteria,
            self.test_cases,
            self.mappings
        )

        self.assertEqual(
            result["summary"]["partially_covered"], 1
        )

    def test_uncovered_requirements(self):

        result = analyze_rtm_gaps(
            self.requirements,
            self.acceptance_criteria,
            self.test_cases,
            self.mappings
        )

        self.assertEqual(
            result["summary"]["uncovered"], 1
        )

    def test_uncovered_acceptance_criteria(self):

        result = analyze_rtm_gaps(
            self.requirements,
            self.acceptance_criteria,
            self.test_cases,
            self.mappings
        )

        self.assertEqual(
            result["summary"]["uncovered_acceptance_criteria"], 1
        )

    def test_requirement_gaps_generated(self):

        result = analyze_rtm_gaps(
            self.requirements,
            self.acceptance_criteria,
            self.test_cases,
            self.mappings
        )

        self.assertEqual(len(result["requirement_gaps"]), 2)

    def test_recommendations_generated(self):

        result = analyze_rtm_gaps(
            self.requirements,
            self.acceptance_criteria,
            self.test_cases,
            self.mappings
        )

        self.assertGreater(
            len(result["recommendations"]), 0
        )

    def test_analysis_method(self):

        result = analyze_rtm_gaps(
            self.requirements,
            self.acceptance_criteria,
            self.test_cases,
            self.mappings
        )

        self.assertEqual(
            result["analysis_method"], "rule_based"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
