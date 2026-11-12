import pytest

from adapters.selenium_testng_adapter import SeleniumTestNGAdapter


VALID_REPORT = """<?xml version="1.0" encoding="UTF-8"?>
<testng-results ignored="0" total="3" passed="1" failed="1" skipped="1">
    <suite name="SeleniumSuite">
        <test name="API Tests">
            <class name="com.orangehrm.test.ApiTest">
                <test-method
                    signature="verifyGetUserAPI()"
                    name="verifyGetUserAPI"
                    started-at="2026-11-12T13:32:56 IST"
                    finished-at="2026-11-12T13:32:58 IST"
                    duration-ms="2226"
                    status="PASS" />

                <test-method
                    signature="verifyInvalidUser()"
                    name="verifyInvalidUser"
                    started-at="2026-11-12T13:33:00 IST"
                    finished-at="2026-11-12T13:33:02 IST"
                    duration-ms="1500"
                    status="FAIL">
                    <exception class="java.lang.AssertionError">
                        <message><![CDATA[Username is not valid]]></message>
                        <full-stacktrace><![CDATA[
java.lang.AssertionError: Username is not valid
    at com.orangehrm.test.ApiTest.verifyInvalidUser(ApiTest.java:45)
                        ]]></full-stacktrace>
                    </exception>
                </test-method>

                <test-method
                    signature="verifySkippedTest()"
                    name="verifySkippedTest"
                    started-at="2026-11-12T13:33:03 IST"
                    finished-at="2026-11-12T13:33:03 IST"
                    duration-ms="0"
                    status="SKIP" />

                <test-method
                    signature="setUp()"
                    name="setUp"
                    is-config="true"
                    status="PASS"
                    duration-ms="100" />
            </class>
        </test>
    </suite>
</testng-results>
"""

METADATA = {
    "project": "Unified QA Platform",
    "run_id": "SEL-TESTNG-001",
    "environment": "QA"
}


def test_normalize_testng_report():
    adapter = SeleniumTestNGAdapter()

    parsed_data = adapter.parse(VALID_REPORT, "xml")
    normalized_run = adapter.normalize(parsed_data, METADATA)

    assert normalized_run.framework == "selenium"
    assert normalized_run.project == "Unified QA Platform"
    assert normalized_run.run_id == "SEL-TESTNG-001"
    assert len(normalized_run.tests) == 3

    assert [test.status for test in normalized_run.tests] == [
        "passed",
        "failed",
        "skipped"
    ]

    assert normalized_run.tests[0].duration_ms == 2226


def test_extract_failure_details():
    adapter = SeleniumTestNGAdapter()

    parsed_data = adapter.parse(VALID_REPORT, "xml")
    normalized_run = adapter.normalize(parsed_data, METADATA)

    failed_test = normalized_run.tests[1]

    assert failed_test.error_message == "Username is not valid"
    assert "java.lang.AssertionError" in failed_test.stack_trace


def test_ignore_testng_configuration_methods():
    adapter = SeleniumTestNGAdapter()

    parsed_data = adapter.parse(VALID_REPORT, "xml")
    normalized_run = adapter.normalize(parsed_data, METADATA)

    test_names = [test.name for test in normalized_run.tests]

    assert not any("setUp" in name for name in test_names)


def test_reject_invalid_xml():
    adapter = SeleniumTestNGAdapter()

    with pytest.raises(ValueError):
        adapter.parse("<testng-results>", "xml")


def test_reject_missing_required_metadata():
    adapter = SeleniumTestNGAdapter()

    parsed_data = adapter.parse(VALID_REPORT, "xml")

    with pytest.raises(ValueError, match="project"):
        adapter.normalize(
            parsed_data,
            {
                "run_id": "SEL-TESTNG-001",
                "environment": "QA"
            }
        )


RETRIED_REPORT = """<?xml version="1.0" encoding="UTF-8"?>
<testng-results retried="1" ignored="1" total="3" passed="1" failed="0" skipped="0">
    <suite name="RetryProbeSuite">
        <test name="API Retry Probe">
            <class name="com.orangehrm.test.ApiRetryProbeTest">
                <test-method retried="true"
                    signature="verifyRetryProbe()[pri:0, instance:com.orangehrm.test.ApiRetryProbeTest@f5ac9e4]"
                    name="verifyRetryProbe"
                    duration-ms="12"
                    status="SKIP">
                    <exception class="java.lang.AssertionError">
                        <message><![CDATA[Intentional first-attempt failure]]></message>
                        <full-stacktrace><![CDATA[
java.lang.AssertionError: Intentional first-attempt failure
at com.orangehrm.test.ApiRetryProbeTest.verifyRetryProbe(ApiRetryProbeTest.java:15)
                        ]]></full-stacktrace>
                    </exception>
                </test-method>
                <test-method
                signature="verifyRetryProbe()[pri:0, instance:com.orangehrm.test.ApiRetryProbeTest@f5ac9e4]"
                name="verifyRetryProbe"
                duration-ms="1"
                status="PASS"/>
            </class>
        </test>
    </suite>
</testng-results>
"""


def test_normalize_retry_attempts_as_one_flaky_test():
    adapter = SeleniumTestNGAdapter()

    parsed_data = adapter.parse(RETRIED_REPORT, "xml")
    normalized_run = adapter.normalize(parsed_data, METADATA)

    assert len(normalized_run.tests) == 1

    retry_test = normalized_run.tests[0]

    assert retry_test.status == "flaky"
    assert retry_test.retry_count == 1
    assert retry_test.duration_ms == 13
    assert retry_test.error_message == "Intentional first-attempt failure"
    assert retry_test.source_file == "ApiRetryProbeTest.java"
    assert retry_test.line_number == 15


def test_retry_attempts_ending_in_failure():
    report = """<testng-results retried="2">
    <suite name="RetrySuite">
        <test name="Retry Tests">
            <class name="com.orangehrm.test.ApiRetryProbeTest">
                <test-method retried="true" signature="verifyRetryProbe()"
                    name="verifyRetryProbe" duration-ms="10" status="SKIP">
                    <exception class="java.lang.AssertionError">
                        <message>First failure</message>
                    </exception>
                </test-method>
                <test-method retried="true" signature="verifyRetryProbe()"
                    name="verifyRetryProbe" duration-ms="20" status="SKIP">
                    <exception class="java.lang.AssertionError">
                        <message>Second failure</message>
                    </exception>
                </test-method>
                <test-method signature="verifyRetryProbe()"
                    name="verifyRetryProbe" duration-ms="30" status="FAIL">
                    <exception class="java.lang.AssertionError">
                        <message>Final failure</message>
                        <full-stacktrace><![CDATA[
java.lang.AssertionError: Final failure
at com.orangehrm.test.ApiRetryProbeTest.verifyRetryProbe(ApiRetryProbeTest.java:25)
                        ]]></full-stacktrace>
                    </exception>
                </test-method>
            </class>
        </test>
    </suite>
</testng-results>"""

    adapter = SeleniumTestNGAdapter()
    parsed = adapter.parse(report, "xml")
    normalized = adapter.normalize(parsed, METADATA)

    assert len(normalized.tests) == 1

    result = normalized.tests[0]

    assert result.status == "failed"
    assert result.retry_count == 2
    assert result.duration_ms == 60
    assert result.error_message == "Final failure"
    assert result.line_number == 25


def test_same_method_without_retry_remains_separate():
    report = """<testng-results>
    <suite name="DataProviderSuite">
        <test name="Repeated Tests">
            <class name="com.orangehrm.test.ApiTest">
                <test-method signature="verifyUser()"
                    name="verifyUser" duration-ms="5" status="PASS"/>
                <test-method signature="verifyUser()"
                    name="verifyUser" duration-ms="7" status="PASS"/>
            </class>
        </test>
    </suite>
</testng-results>"""

    adapter = SeleniumTestNGAdapter()
    parsed = adapter.parse(report, "xml")
    normalized = adapter.normalize(parsed, METADATA)

    assert len(normalized.tests) == 2
    assert all(test.status == "passed" for test in normalized.tests)
    assert all(test.retry_count == 0 for test in normalized.tests)
    assert normalized.tests[0].test_id != normalized.tests[1].test_id
