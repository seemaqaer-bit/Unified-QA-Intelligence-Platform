import json
import os

import httpx

from backend.services.requirement_extractor import extract_requirements


class RequirementNormalizationError(Exception):
    """Base error for requirement normalization."""


class LLMConfigurationError(RequirementNormalizationError):
    """Invalid LLM configuration."""


class LLMUnavailableError(RequirementNormalizationError):
    """Ollama is unavailable or did not respond."""


class LLMResponseError(RequirementNormalizationError):
    """Ollama returned invalid or unusable output."""


class DocumentTooLargeError(RequirementNormalizationError):
    """Document exceeds the configured input limit."""


ALLOWED_PRIORITIES = {
    "low",
    "medium",
    "high",
    "critical",
}


def _get_settings():
    try:
        timeout = float(os.environ.get("QA_LLM_TIMEOUT", "180"))
        context_length = int(
            os.environ.get("OLLAMA_CONTEXT_LENGTH", "2048")
        )
        max_input_chars = int(
            os.environ.get("QA_LLM_MAX_INPUT_CHARS", "5000")
        )
    except (TypeError, ValueError) as exc:
        raise LLMConfigurationError(
            "Invalid numeric LLM environment configuration."
        ) from exc

    if timeout <= 0 or context_length <= 0 or max_input_chars <= 0:
        raise LLMConfigurationError(
            "LLM timeout, context length and input limit must be positive."
        )

    return {
        "provider": os.environ.get(
            "QA_LLM_PROVIDER", "ollama"
        ).strip().lower(),
        "base_url": os.environ.get(
            "OLLAMA_BASE_URL", "http://127.0.0.1:11434"
        ).rstrip("/"),
        "model": os.environ.get(
            "OLLAMA_MODEL", "qwen3:0.6b"
        ).strip(),
        "timeout": timeout,
        "context_length": context_length,
        "max_input_chars": max_input_chars,
    }


def _normalize_items(items):
    if not isinstance(items, list) or not items:
        raise LLMResponseError(
            "No valid requirements were returned."
        )

    normalized = []
    warnings = []

    for index, item in enumerate(items, start=1):

        if not isinstance(item, dict):
            raise LLMResponseError(
                f"Requirement {index} must be a JSON object."
            )

        title = item.get("title")
        description = item.get("description", "")
        requirement_key = item.get("requirement_key")
        priority = item.get("priority", "medium")
        criteria = item.get("acceptance_criteria", [])

        if not isinstance(title, str) or not title.strip():
            raise LLMResponseError(
                f"Requirement {index} has a missing or invalid title."
            )

        if not isinstance(description, str):
            raise LLMResponseError(
                f"Requirement {index} has an invalid description."
            )

        if requirement_key is not None and not isinstance(
            requirement_key, str
        ):
            raise LLMResponseError(
                f"Requirement {index} has an invalid requirement key."
            )

        if not isinstance(priority, str):
            raise LLMResponseError(
                f"Requirement {index} has an invalid priority."
            )

        priority = priority.strip().lower()

        if priority not in ALLOWED_PRIORITIES:
            priority = "medium"
            warnings.append(
                f"Requirement {index}: invalid priority replaced "
                "with medium."
            )

        if not isinstance(criteria, list):
            raise LLMResponseError(
                f"Requirement {index} acceptance criteria must be a list."
            )

        clean_criteria = []

        for criterion in criteria:
            if not isinstance(criterion, str) or not criterion.strip():
                raise LLMResponseError(
                    f"Requirement {index} contains an invalid "
                    "acceptance criterion."
                )

            clean_criteria.append(criterion.strip())

        if not clean_criteria:
            warnings.append(
                f"Requirement {index} has no acceptance criteria. "
                "Human review is required."
            )

        normalized.append({
            "requirement_key": (
                requirement_key.strip()
                if requirement_key and requirement_key.strip()
                else None
            ),
            "title": title.strip(),
            "description": description.strip(),
            "priority": priority,
            "acceptance_criteria": clean_criteria,
        })

    return normalized, warnings


def _extract_with_ollama(document_text, settings):

    if settings["provider"] != "ollama":
        raise LLMConfigurationError(
            f"Unsupported LLM provider: {settings['provider']}"
        )

    if not settings["base_url"] or not settings["model"]:
        raise LLMConfigurationError(
            "Ollama base URL and model must be configured."
        )

    if len(document_text) > settings["max_input_chars"]:
        raise DocumentTooLargeError(
            f"Document contains {len(document_text)} characters; "
            f"the configured limit is {settings['max_input_chars']}. "
            "No content was truncated. Split the document into smaller "
            "sections or increase QA_LLM_MAX_INPUT_CHARS carefully."
        )

    prompt = f"""
You are a requirement extraction assistant.

Extract only requirements explicitly supported by the source document.

Rules:
1. Never invent requirements, features, business rules or acceptance criteria.
2. Never invent requirement IDs.
3. If an explicit requirement ID is not present, use null.
4. Keep the original meaning of the source.
5. Do not convert assumptions into requirements.
6. If acceptance criteria are not stated, return an empty list.
7. Do not generate test cases.
8. Return valid JSON only.

Required JSON structure:
{{
  "requirements": [
    {{
      "requirement_key": null,
      "title": "Requirement title",
      "description": "Requirement description",
      "priority": "medium",
      "acceptance_criteria": []
    }}
  ]
}}

Priority must be one of: low, medium, high, critical.
Use medium when priority is not explicitly stated.

SOURCE DOCUMENT:
{document_text}
"""

    payload = {
        "model": settings["model"],
        "stream": False,
        "format": "json",
        "messages": [
            {
                "role": "user",
                "content": prompt,
            }
        ],
        "options": {
            "temperature": 0,
            "num_ctx": settings["context_length"],
        },
    }

    try:
        response = httpx.post(
            f"{settings['base_url']}/api/chat",
            json=payload,
            timeout=settings["timeout"],
        )
        response.raise_for_status()

    except httpx.HTTPError as exc:
        raise LLMUnavailableError(
            "Could not communicate with Ollama. Check that Ollama "
            "is running and the configured model is available."
        ) from exc

    try:
        response_data = response.json()
        content = response_data["message"]["content"]

        if not isinstance(content, str) or not content.strip():
            raise ValueError("Empty model response.")

        parsed = json.loads(content)

    except (ValueError, KeyError, TypeError) as exc:
        raise LLMResponseError(
            "Ollama returned invalid JSON or an unexpected response."
        ) from exc

    if not isinstance(parsed, dict):
        raise LLMResponseError(
            "Ollama response root must be a JSON object."
        )

    return parsed.get("requirements")


def normalize_requirements(document_text: str) -> dict:
    """
    Normalize structured or unstructured requirement documents.

    Returns:
        {
            "requirements": [...],
            "extraction_method": "regex" | "ollama",
            "warnings": [...]
        }
    """

    if not isinstance(document_text, str) or not document_text.strip():
        raise RequirementNormalizationError(
            "Document text is empty or invalid."
        )

    document_text = document_text.strip()

    # First attempt: preserve the existing structured extractor.
    structured_items = extract_requirements(document_text)

    if structured_items:
        normalized, warnings = _normalize_items(structured_items)

        return {
            "requirements": normalized,
            "extraction_method": "regex",
            "warnings": warnings,
        }

    # Second attempt: use local Ollama for unstructured documents.
    settings = _get_settings()

    llm_items = _extract_with_ollama(
        document_text,
        settings,
    )

    normalized, warnings = _normalize_items(llm_items)

    # Never accept an ID that cannot be found in the source document.
    for index, item in enumerate(normalized, start=1):

        key = item["requirement_key"]

        if key and key.casefold() not in document_text.casefold():
            item["requirement_key"] = None
            warnings.append(
                f"Requirement {index}: model-generated ID was not "
                "found in the source and was discarded."
            )

        if item["requirement_key"] is None:
            warnings.append(
                f"Requirement {index}: source requirement ID is missing. "
                "Human review is required."
            )

    return {
        "requirements": normalized,
        "extraction_method": "ollama",
        "warnings": warnings,
    }
