import json
import httpx

from api_automation_engine import execute_api_test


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

    return httpx.Response(404, json={"message": "Not found"})


transport = httpx.MockTransport(mock_handler)


def check(name, condition):
    if not condition:
        raise AssertionError(f"FAILED: {name}")

    print(f"PASSED: {name}")


# TEST 1: GET request + status + JSON path
get_result = execute_api_test(
    {
        "test_id": "API-TC-001",
        "name": "Get user details",
        "method": "GET",
        "url": "https://example.test/users/1",
        "assertions": [
            {"type": "status_code", "expected": 200},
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

check("GET request execution", get_result["status"] == "passed")
check("GET response status", get_result["response_status_code"] == 200)
check("GET assertions", len(get_result["assertions"]) == 3)


# TEST 2: POST request + JSON body
post_result = execute_api_test(
    {
        "test_id": "API-TC-002",
        "name": "Create user",
        "method": "POST",
        "url": "https://example.test/users",
        "json_body": {
            "name": "New User"
        },
        "assertions": [
            {"type": "status_code", "expected": 201},
            {
                "type": "json_path",
                "path": "name",
                "expected": "New User"
            }
        ]
    },
    transport=transport
)

check("POST request execution", post_result["status"] == "passed")
check("POST response status", post_result["response_status_code"] == 201)


# TEST 3: JSON Schema validation
schema_result = execute_api_test(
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
                    "required": ["id", "name", "active"],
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

check("JSON Schema validation", schema_result["status"] == "passed")


# TEST 4: Response time assertion
time_result = execute_api_test(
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

check("Response time assertion", time_result["status"] == "passed")


# TEST 5: Failed assertion
failed_result = execute_api_test(
    {
        "test_id": "API-TC-005",
        "name": "Verify failed assertion",
        "method": "GET",
        "url": "https://example.test/users/1",
        "assertions": [
            {"type": "status_code", "expected": 404}
        ]
    },
    transport=transport
)

check("Failed assertion detection", failed_result["status"] == "failed")
check("Failure category", failed_result["failure_category"] == "assertion")


# TEST 6: Invalid HTTP method
invalid_result = execute_api_test(
    {
        "test_id": "API-TC-006",
        "name": "Invalid method",
        "method": "TRACE",
        "url": "https://example.test/users/1"
    },
    transport=transport
)

check("Invalid method handling", invalid_result["status"] == "error")


print("\n--------------------------------")
print("API AUTOMATION ENGINE TEST SUMMARY")
print("--------------------------------")
print("Total tests: 6")
print("Passed: 6")
print("Failed: 0")
print("All functional checks completed.")
