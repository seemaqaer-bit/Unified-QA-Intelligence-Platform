import json

import httpx
import pytest

from backend.services import intelligent_requirement_normalizer as normalizer


class MockOllamaResponse:

    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        return None

    def json(self):
        return {
            "message": {
                "content": self.content
            }
        }


def configure_ollama(monkeypatch):
    monkeypatch.setenv("QA_LLM_PROVIDER", "ollama")
    monkeypatch.setenv(
        "OLLAMA_BASE_URL",
        "http://127.0.0.1:11434"
    )
    monkeypatch.setenv("OLLAMA_MODEL", "qwen3:0.6b")
    monkeypatch.setenv("QA_LLM_TIMEOUT", "10")
    monkeypatch.setenv("OLLAMA_CONTEXT_LENGTH", "2048")
    monkeypatch.setenv("QA_LLM_MAX_INPUT_CHARS", "5000")


def test_structured_document_uses_existing_regex(monkeypatch):

    def unexpected_ollama_call(*args, **kwargs):
        pytest.fail("Ollama should not be called for structured documents.")

    monkeypatch.setattr(
        normalizer.httpx,
        "post",
        unexpected_ollama_call
    )

    document = """
Requirement ID: REQ-001
Title: User Login
Description: User should log in securely.
Acceptance Criteria:
1. User can log in with valid credentials.
2. Invalid credentials should be rejected.
"""

    result = normalizer.normalize_requirements(document)

    assert result["extraction_method"] == "regex"
    assert len(result["requirements"]) == 1

    requirement = result["requirements"][0]

    assert requirement["requirement_key"] == "REQ-001"
    assert requirement["title"] == "User Login"
    assert len(requirement["acceptance_criteria"]) == 2


def test_unstructured_document_uses_ollama(monkeypatch):

    configure_ollama(monkeypatch)

    response_content = json.dumps({
        "requirements": [
            {
                "requirement_key": None,
                "title": "User Login",
                "description": "Users can log in to the application.",
                "priority": "medium",
                "acceptance_criteria": [
                    "Users can log in with valid credentials."
                ]
            }
        ]
    })

    monkeypatch.setattr(
        normalizer.httpx,
        "post",
        lambda *args, **kwargs: MockOllamaResponse(response_content)
    )

    document = """
The application should allow users to log in.
Users must provide valid credentials.
"""

    result = normalizer.normalize_requirements(document)

    assert result["extraction_method"] == "ollama"
    assert len(result["requirements"]) == 1

    requirement = result["requirements"][0]

    assert requirement["requirement_key"] is None
    assert requirement["title"] == "User Login"
    assert len(requirement["acceptance_criteria"]) == 1

    assert any(
        "source requirement ID is missing" in warning
        for warning in result["warnings"]
    )


def test_model_generated_requirement_id_is_discarded(monkeypatch):

    configure_ollama(monkeypatch)

    response_content = json.dumps({
        "requirements": [
            {
                "requirement_key": "REQ-999",
                "title": "Password Reset",
                "description": "Users can reset passwords.",
                "priority": "high",
                "acceptance_criteria": [
                    "User receives a password reset link."
                ]
            }
        ]
    })

    monkeypatch.setattr(
        normalizer.httpx,
        "post",
        lambda *args, **kwargs: MockOllamaResponse(response_content)
    )

    result = normalizer.normalize_requirements(
        "Users should be able to reset their passwords."
    )

    requirement = result["requirements"][0]

    assert requirement["requirement_key"] is None

    assert any(
        "model-generated ID was not found" in warning
        for warning in result["warnings"]
    )


def test_invalid_ollama_json_is_rejected(monkeypatch):

    configure_ollama(monkeypatch)

    monkeypatch.setattr(
        normalizer.httpx,
        "post",
        lambda *args, **kwargs: MockOllamaResponse(
            "This is not valid JSON"
        )
    )

    with pytest.raises(normalizer.LLMResponseError):
        normalizer.normalize_requirements(
            "The application should support user registration."
        )


def test_ollama_connection_error_is_reported(monkeypatch):

    configure_ollama(monkeypatch)

    def raise_connection_error(*args, **kwargs):
        raise httpx.ConnectError("Ollama unavailable")

    monkeypatch.setattr(
        normalizer.httpx,
        "post",
        raise_connection_error
    )

    with pytest.raises(normalizer.LLMUnavailableError):
        normalizer.normalize_requirements(
            "The application should support user registration."
        )


def test_oversized_document_is_not_truncated(monkeypatch):

    configure_ollama(monkeypatch)

    monkeypatch.setenv("QA_LLM_MAX_INPUT_CHARS", "20")

    def unexpected_ollama_call(*args, **kwargs):
        pytest.fail("Ollama must not receive an oversized document.")

    monkeypatch.setattr(
        normalizer.httpx,
        "post",
        unexpected_ollama_call
    )

    document = (
        "The application should support user registration "
        "and secure login."
    )

    with pytest.raises(normalizer.DocumentTooLargeError):
        normalizer.normalize_requirements(document)


def test_empty_document_is_rejected():

    with pytest.raises(normalizer.RequirementNormalizationError):
        normalizer.normalize_requirements("   ")


def test_invalid_acceptance_criterion_is_rejected():

    with pytest.raises(normalizer.LLMResponseError):
        normalizer._normalize_items([
            {
                "requirement_key": None,
                "title": "User Login",
                "description": "Login requirement",
                "acceptance_criteria": [""]
            }
        ])

@pytest.mark.parametrize(
    "criteria_text, expected",
    [
        (
            "1. User can log in.\n2. Invalid credentials are rejected.",
            [
                "User can log in.",
                "Invalid credentials are rejected."
            ]
        ),
        (
            "- User can log in.\n- Invalid credentials are rejected.",
            [
                "User can log in.",
                "Invalid credentials are rejected."
            ]
        ),
        (
            "AC1: User can log in.\nAC2: Invalid credentials are rejected.",
            [
                "User can log in.",
                "Invalid credentials are rejected."
            ]
        ),
        (
            "Given a registered user\n"
            "When valid credentials are entered\n"
            "Then login succeeds",
            [
                "Given a registered user When valid credentials are entered Then login succeeds"
            ]
        )
    ]
)
def test_structured_acceptance_criteria_formats(
    criteria_text,
    expected
):
    from backend.services.requirement_extractor import (
        _extract_acceptance_criteria
    )

    assert _extract_acceptance_criteria(criteria_text) == expected
       