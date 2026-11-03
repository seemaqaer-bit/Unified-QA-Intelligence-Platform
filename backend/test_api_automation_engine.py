
import json
import httpx
import pytest

from api_automation_engine import execute_api_test


# Mock API Handler
def mock_handler(request):

    if request.url.path == "/users/1":
        return httpx.Response(
            200,
            json={
                "id": 1,
                "name": "Seema",
                "active": True
            }
        )

    if request.url.path == "/users":

        request_body = json.loads(request.content.decode())

        assert request_body["name"] == "New User"

        return httpx.Response(
            201,
            json={
                "id": 2,
                "name": "New User",
                "active": True
            }
        )

    return httpx.Response(
        404,
        json={"message": "Not found"}
    )


# Pytest Fixture
@pytest.fixture
def transport():
    return httpx.MockTransport(mock_handler)


# TEST 1: GET Request + Status Code + JSON Path
def test_get_request_and_json_path(transport):

    result = execute_api_test(
        {
            "test_id": "API-TC-001",
            "name": "Get user details",
            "method": "GET",
            "url": "https://example.test/users/1",
            "assertions": [
                {
                    "type": "status_code",
                    "expected": 200
                },
                {
                    "type": "json_path",
                    "path": "id",
                    "expected": 1
                },
                {
                    "type": "json_path",
                    "path": "name",
                    "expected": "Seema"
                }
            ]
        },
        transport=transport
    )

    assert result["status"] == "passed"
    assert result["response_status_code"] == 200
    assert len(result["assertions"]) == 3


# TEST 2: POST Request + JSON Body
def test_post_request_and_json_body(transport):

    result = execute_api_test(
        {
            "test_id": "API-TC-002",
            "name": "Create user",
            "method": "POST",
            "url": "https://example.test/users",
            "json_body": {
                "name": "New User"
            },
            "assertions": [
                {
                    "type": "status_code",
                    "expected": 201
                },
                {
                    "type": "json_path",
                    "path": "name",
                    "expected": "New User"
                }
            ]
        },
        transport=transport
    )

    assert result["status"] == "passed"
    assert result["response_status_code"] == 201


# TEST 3: JSON Schema Validation
def test_json_schema_validation(transport):

    result = execute_api_test(
        {
            "test_id": "API-TC-003",
            "name": "Validate user response schema",
            "method": "GET",
            "url": "https://example.test/users/1",
            "assertions": [
                {
                    "type": "json_schema",
                    "schema": {
                        "type": "object",
                        "required": [
                            "id",
                            "name",
                            "active"
                        ],
                        "properties": {
                            "id": {"type": "integer"},
                            "name": {"type": "string"},
                            "active": {"type": "boolean"}
                        }
                    }
                }
            ]
        },
        transport=transport
    )

    assert result["status"] == "passed"


# TEST 4: Response Time Assertion
def test_response_time_assertion(transport):

    result = execute_api_test(
        {
            "test_id": "API-TC-004",
            "name": "Check response time",
            "method": "GET",
            "url": "https://example.test/users/1",
            "assertions": [
                {
                    "type": "response_time",
                    "max_ms": 10000
                }
            ]
        },
        transport=transport
    )

    assert result["status"] == "passed"


# TEST 5: Failed Assertion Detection
def test_failed_assertion_detection(transport):

    result = execute_api_test(
        {
            "test_id": "API-TC-005",
            "name": "Verify failed assertion",
            "method": "GET",
            "url": "https://example.test/users/1",
            "assertions": [
                {
                    "type": "status_code",
                    "expected": 404
                }
            ]
        },
        transport=transport
    )

    assert result["status"] == "failed"
    assert result["failure_category"] == "assertion"


# TEST 6: Invalid HTTP Method
def test_invalid_http_method_handling(transport):

    result = execute_api_test(
        {
            "test_id": "API-TC-006",
            "name": "Invalid method",
            "method": "TRACE",
            "url": "https://example.test/users/1"
        },
        transport=transport
    )

    assert result["status"] == "error"
