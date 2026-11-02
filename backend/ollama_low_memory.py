
import json
import os
import threading
import urllib.request
import urllib.error


OLLAMA_BASE_URL = os.getenv(
    "OLLAMA_BASE_URL",
    "http://127.0.0.1:11434"
).rstrip("/")

OLLAMA_MODEL = os.getenv(
    "OLLAMA_MODEL",
    "qwen3:0.6b"
)

OLLAMA_TIMEOUT = int(os.getenv("OLLAMA_TIMEOUT", "180"))

# Keep requests sequential within this Python process.
_REQUEST_LOCK = threading.Lock()


class OllamaError(Exception):
    """Raised when local Ollama processing fails."""


def check_ollama():
    """Check whether the local Ollama server is responding."""

    url = f"{OLLAMA_BASE_URL}/api/tags"
    request = urllib.request.Request(url, method="GET")

    try:
        with urllib.request.urlopen(
            request,
            timeout=10
        ) as response:
            data = json.loads(response.read().decode("utf-8"))

        models = [
            item.get("name", "")
            for item in data.get("models", [])
        ]

        return {
            "available": True,
            "configured_model": OLLAMA_MODEL,
            "installed_models": models
        }

    except Exception as exc:
        raise OllamaError(
            f"Ollama server is not available: {exc}"
        ) from exc


def generate_json(prompt, system_prompt=None):
    """
    Generate structured JSON using the local Ollama model.

    Memory-conscious settings:
    - Context: 2048 tokens
    - One request at a time per Python process
    - Model keep-alive: 1 minute
    - Limited output tokens
    """

    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Prompt cannot be empty.")

    system_message = system_prompt or (
        "You are a software QA requirement analysis assistant. "
        "Return valid JSON only. "
        "Do not invent requirements or unsupported business rules. "
        "Clearly identify assumptions and missing information."
    )

    payload = {
        "model": OLLAMA_MODEL,
        "messages": [
            {
                "role": "system",
                "content": system_message
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        "stream": False,
        "format": "json",
        "keep_alive": "1m",
        "options": {
            "num_ctx": 2048,
            "num_predict": 1000,
            "temperature": 0.1
        }
    }

    request = urllib.request.Request(
        url=f"{OLLAMA_BASE_URL}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with _REQUEST_LOCK:
            with urllib.request.urlopen(
                request,
                timeout=OLLAMA_TIMEOUT
            ) as response:
                response_data = json.loads(
                    response.read().decode("utf-8")
                )

        content = (
            response_data
            .get("message", {})
            .get("content", "")
        )

        if not content:
            raise OllamaError(
                "Ollama returned an empty response."
            )

        try:
            return json.loads(content)

        except json.JSONDecodeError as exc:
            raise OllamaError(
                "Model response was not valid JSON."
            ) from exc

    except urllib.error.HTTPError as exc:
        details = exc.read().decode(
            "utf-8",
            errors="replace"
        )
        raise OllamaError(
            f"Ollama HTTP error {exc.code}: {details}"
        ) from exc

    except urllib.error.URLError as exc:
        raise OllamaError(
            f"Cannot connect to Ollama: {exc.reason}"
        ) from exc

    except TimeoutError as exc:
        raise OllamaError(
            "Ollama request timed out."
        ) from exc


if __name__ == "__main__":

    print("Checking local Ollama...")

    try:
        status = check_ollama()
        print(json.dumps(status, indent=2))

        result = generate_json(
            """
            Analyze this software requirement:

            The system should allow users to reset
            their password using a registered email address.

            Return JSON with:
            positive_scenarios,
            negative_scenarios,
            boundary_scenarios,
            assumptions,
            missing_information.

            Do not invent requirements.
            """
        )

        print("\nLLM RESPONSE:")
        print(json.dumps(result, indent=2))

    except (OllamaError, ValueError) as exc:
        print(f"\nERROR: {exc}")

