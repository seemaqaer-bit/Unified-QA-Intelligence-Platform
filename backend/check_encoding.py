import json
from pathlib import Path

report_path = Path(
    r"D:\PlaywrightProject\test-results\playwright-report.json"
)

if not report_path.exists():
    print("ERROR: Report not found")
    raise SystemExit(1)

with report_path.open("r", encoding="utf-8") as file:
    report = json.load(file)


def inspect_text(data):
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, str):
                if "locator resolved" in value or "unexpected value" in value:
                    print("\n--- ORIGINAL ERROR TEXT ---")
                    print(repr(value[:1000]))

            inspect_text(value)

    elif isinstance(data, list):
        for item in data:
            inspect_text(item)


print("Report loaded successfully.")
inspect_text(report)