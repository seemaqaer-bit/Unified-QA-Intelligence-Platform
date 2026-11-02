
import json
import os
import re
import urllib.error
import urllib.request
from typing import Any


class LLMProviderError(Exception):
    """Raised when an LLM provider request fails."""


def get_provider_config() -> dict[str, Any]:
    """Read provider configuration from environment variables."""

    provider = os.getenv("QA_LLM_PROVIDER", "none").strip().lower()

    if provider not in ("openai", "ollama", "none"):
        raise LLMProviderError(
            "Unsupported provider. Use openai, ollama, or none."
        )

    return {
        "provider": provider,
        "openai_model": os.getenv("OPENAI_MODEL", "").strip(),
        "openai_api_key": os.getenv("OPENAI_API_KEY", "").strip(),
        "openai_base_url": os.getenv(
            "OPENAI_BASE_URL",
            "https://api.openai.com/v1",
        ).rstrip("/"),
        "ollama_model": os.getenv("OLLAMA_MODEL", "").strip(),
        "ollama_base_url": os.getenv(
            "OLLAMA_BASE_URL",
            "http://localhost:11434",
        ).rstrip("/"),
        "timeout": int(os.getenv("QA_LLM_TIMEOUT", "60")),
    }


def get_provider_status() -> dict[str, Any]:
    """Return safe configuration details without exposing credentials."""

    config = get_provider_config()
    provider = config["provider"]

    if provider == "openai":
        configured = bool(
            config["openai_api_key"] and config["openai_model"]
        )
        model = config["openai_model"] or None

    elif provider == "ollama":
        configured = bool(config["ollama_model"])
        model = config["ollama_model"] or None

    else:
        configured = True
        model = None

    return {
        "provider": provider,
        "model": model,
        "configured": configured,
        "mode": "rules_only" if provider == "none" else "hybrid",
    }


def _send_request(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: int,
) -> dict[str, Any]:
    """Send an HTTP POST request and return JSON response."""

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=timeout,
        ) as response:

            response_body = response.read().decode("utf-8")

            return json.loads(response_body)

    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode(
            "utf-8",
            errors="replace",
        )

        raise LLMProviderError(
            f"LLM provider returned HTTP {exc.code}: {error_body[:1000]}"
        ) from exc

    except urllib.error.URLError as exc:
        raise LLMProviderError(
            f"Could not connect to the LLM provider: {exc.reason}"
        ) from exc

    except TimeoutError as exc:
        raise LLMProviderError(
            "LLM provider request timed out."
        ) from exc

    except json.JSONDecodeError as exc:
        raise LLMProviderError(
            "LLM provider returned an invalid JSON response."
        ) from exc


def _extract_json(content: str) -> dict[str, Any]:
    """Parse structured JSON returned by an LLM."""

    if not isinstance(content, str) or not content.strip():
        raise LLMProviderError("LLM returned empty content.")

    content = content.strip()

    # Handle optional Markdown code fences.
    content = re.sub(
        r"^```(?:json)?\s*",
        "",
        content,
        flags=re.IGNORECASE,
    )

    content = re.sub(r"\s*```$", "", content)

    try:
        result = json.loads(content)

    except json.JSONDecodeError as exc:
        raise LLMProviderError(
            "LLM response could not be parsed as JSON."
        ) from exc

    if not isinstance(result, dict):
        raise LLMProviderError(
            "LLM response must be a JSON object."
        )

    return result


def _call_openai(
    system_prompt: str,
    user_prompt: str,
    config: dict[str, Any],
) -> dict[str, Any]:

    if not config["openai_api_key"]:
        raise LLMProviderError(
            "OPENAI_API_KEY is not configured."
        )

    if not config["openai_model"]:
        raise LLMProviderError(
            "OPENAI_MODEL is not configured."
        )

    url = (
        config["openai_base_url"]
        + "/chat/completions"
    )

    payload = {
        "model": config["openai_model"],
        "messages": [
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": user_prompt,
            },
        ],
        "response_format": {
            "type": "json_object"
        },
        "temperature": 0,
    }

    headers = {
        "Content-Type": "application/json",
        "Authorization": (
            "Bearer " + config["openai_api_key"]
        ),
    }

    response = _send_request(
        url,
        payload,
        headers,
        config["timeout"],
    )

    try:
        content = response["choices"][0]["message"]["content"]

    except (KeyError, IndexError, TypeError) as exc:
        raise LLMProviderError(
            "Unexpected OpenAI response structure."
        ) from exc

    return _extract_json(content)


def _call_ollama(
    system_prompt: str,
    user_prompt: str,
    config: dict[str, Any],
) -> dict[str, Any]:

    if not config["ollama_model"]:
        raise LLMProviderError(
            "OLLAMA_MODEL is not configured."
        )

    url = config["ollama_base_url"] + "/api/chat"

    payload = {
        "model": config["ollama_model"],
        "messages": [
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": user_prompt,
            },
        ],
        "stream": False,
        "format": "json",
        "options": {
            "temperature": 0,
        },
    }

    headers = {
        "Content-Type": "application/json",
    }

    response = _send_request(
        url,
        payload,
        headers,
        config["timeout"],
    )

    try:
        content = response["message"]["content"]

    except (KeyError, TypeError) as exc:
        raise LLMProviderError(
            "Unexpected Ollama response structure."
        ) from exc

    return _extract_json(content)


def generate_json(
    system_prompt: str,
    user_prompt: str,
) -> dict[str, Any]:
    """
    Generate structured JSON using the configured LLM provider.

    Supported providers:
    - openai
    - ollama

    If provider is none, LLM execution is disabled.
    """

    config = get_provider_config()
    provider = config["provider"]

    if provider == "none":
        raise LLMProviderError(
            "No LLM provider selected. Rules-only mode is active."
        )

    if not system_prompt.strip() or not user_prompt.strip():
        raise ValueError(
            "System prompt and user prompt are required."
        )

    if provider == "openai":
        return _call_openai(
            system_prompt,
            user_prompt,
            config,
        )

    if provider == "ollama":
        return _call_ollama(
            system_prompt,
            user_prompt,
            config,
        )

    raise LLMProviderError(
        "Unsupported LLM provider."
    )
