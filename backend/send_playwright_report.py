
import json
import urllib.request
import urllib.error
import uuid
import sys
from datetime import datetime
from pathlib import Path

from adapters.playwright_adapter import PlaywrightAdapter


# Playwright JSON report location
report_path = Path(
    r"D:\PlaywrightProject\test-results\playwright-report.json"
)

# Check report availability
if not report_path.exists():
    print("ERROR: Playwright JSON report not found!")
    sys.exit(1)


# Read JSON report
with report_path.open("r", encoding="utf-8") as file:
    report = json.load(file)


# Generate unique Run ID for every execution
timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
unique_id = uuid.uuid4().hex[:6].upper()
run_id = f"PW-{timestamp}-{unique_id}"


# Normalize Playwright report
adapter = PlaywrightAdapter()

parsed_data = adapter.parse(report, "json")

normalized_run = adapter.normalize(
    parsed_data,
    {
        "project": "Unified QA Platform",
        "run_id": run_id,
        "environment": "QA"
    }
)

payload = normalized_run.model_dump(mode="json")


# Submit report to FastAPI
url = "http://127.0.0.1:8000/api/test-runs"

request = urllib.request.Request(
    url,
    data=json.dumps(payload).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="POST"
)

try:
    with urllib.request.urlopen(request, timeout=30) as response:

        response_data = response.read().decode("utf-8")

        print("\n--- API RESPONSE ---")
        print("HTTP Status:", response.status)
        print("Run ID:", run_id)
        print(response_data)

except urllib.error.HTTPError as error:
    print("HTTP Error:", error.code)
    print(error.read().decode("utf-8"))
    sys.exit(1)

except Exception as error:
    print("Connection Error:", str(error))
    sys.exit(1)
