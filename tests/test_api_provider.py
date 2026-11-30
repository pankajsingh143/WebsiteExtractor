import json
import pytest


from urllib.error import HTTPError
from src.providers.api_provider import APIProvider
from src.providers.base import EnrichmentRequest
from io import BytesIO


class MockResponse:
    def __init__(self, data):
        self.data = json.dumps(data).encode("utf-8")

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


def test_api_provider_sends_config_and_parses_response(monkeypatch):
    captured = {}

    mock_response_data = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "contactRoles": [
                                {"email": "info@example.com", "role": "general"}
                            ]
                        }
                    )
                }
            }
        ]
    }

    def mock_urlopen(http_request, timeout):
        captured["url"] = http_request.full_url
        captured["headers"] = dict(http_request.header_items())
        captured["payload"] = json.loads(http_request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return MockResponse(mock_response_data)

    class MockOpener:
        def open(self, http_request, timeout):
            return mock_urlopen(http_request, timeout)

    def mock_build_opener(*handlers):
        return MockOpener()

    monkeypatch.setattr(
        "src.providers.api_provider.build_opener",
        mock_build_opener,
    )

    provider = APIProvider(
        api_url="https://llm.example.com/v1/chat/completions",
        api_key="test-api-key",
        model="test-model",
        timeout=45,
    )

    request = EnrichmentRequest(
        website_url="https://example.com",
        extracted_emails=["info@example.com"],
    )

    result = provider.enrich(request)

    assert captured["url"] == "https://llm.example.com/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer test-api-key"
    assert captured["timeout"] == 45
    assert captured["payload"]["model"] == "test-model"
    assert captured["payload"]["temperature"] == 0
    assert captured["payload"]["response_format"] == {"type": "json_object"}

    assert result.contact_roles == [{"email": "info@example.com", "role": "general"}]
    assert result.business_name is None
    assert result.services == []
    assert result.evidence == {}
    assert "reasoning_effort" not in captured["payload"]


def test_api_provider_works_without_api_key(monkeypatch):
    captured = {}

    mock_response_data = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "contactRoles": [],
                        }
                    )
                }
            }
        ]
    }

    def mock_urlopen(http_request, timeout):
        captured["headers"] = dict(http_request.header_items())
        return MockResponse(mock_response_data)

    class MockOpener:
        def open(self, http_request, timeout):
            return mock_urlopen(http_request, timeout)

    def mock_build_opener(*handlers):
        return MockOpener()

    monkeypatch.setattr("src.providers.api_provider.build_opener", mock_build_opener)

    provider = APIProvider(
        api_url="http://localhost:1234/v1/chat/completions",
        model="test-model",
    )

    provider.enrich(
        EnrichmentRequest(
            website_url="https://example.com",
            extracted_emails=[],
        )
    )

    assert "Authorization" not in captured["headers"]


def test_api_provider_rejects_redirects(monkeypatch):
    def mock_build_opener(*handlers):
        class MockOpener:
            def open(self, http_request, timeout):
                raise HTTPError(
                    http_request.full_url,
                    302,
                    "Found",
                    {},
                    None,
                )

        return MockOpener()

    monkeypatch.setattr(
        "src.providers.api_provider.build_opener",
        mock_build_opener,
    )

    provider = APIProvider(
        api_url="https://llm.example.com/v1/chat/completions",
        model="test-model",
    )

    request = EnrichmentRequest(
        website_url="https://example.com",
        extracted_emails=[],
    )

    with pytest.raises(ValueError, match="redirects are not allowed"):
        provider.enrich(request)


# Add Test for APIProvider to check if it captures http error body and  raises RuntimeError with the error message.
def test_api_provider_captures_http_error_body(monkeypatch):
    error_body = b'{"error": {"message": "Invalid request parameter"}}'

    def mock_build_opener(*handlers):
        class MockOpener:
            def open(self, http_request, timeout):
                raise HTTPError(
                    http_request.full_url,
                    500,
                    "Internal Server Error",
                    {},
                    BytesIO(error_body),
                )

        return MockOpener()

    monkeypatch.setattr(
        "src.providers.api_provider.build_opener",
        mock_build_opener,
    )

    provider = APIProvider(
        api_url="https://llm.example.com/v1/chat/completions",
        model="test-model",
    )

    request = EnrichmentRequest(
        website_url="https://example.com",
        extracted_emails=[],
    )

    with pytest.raises(RuntimeError, match="LLM API returned HTTP 500") as exc_info:
        provider.enrich(request)

    assert "Invalid request parameter" in str(exc_info.value)


@pytest.mark.parametrize(
    "api_url, expected_provider",
    [
        ("http://localhost:11434/v1/chat/completions", "ollama"),
        ("http://127.0.0.1:11434/v1/chat/completions", "ollama"),
        ("https://openrouter.ai/api/v1/chat/completions", "openrouter"),
        ("https://llm.example.com/v1/chat/completions", "api"),
    ],
)
def test_detect_provider(api_url, expected_provider):
    provider = APIProvider(
        api_url=api_url,
        model="test-model",
    )

    assert provider.provider_name == expected_provider


def test_openrouter_disables_reasoning(monkeypatch):
    captured = {}

    class MockOpener:
        def open(self, http_request, timeout):
            captured["payload"] = json.loads(http_request.data.decode("utf-8"))
            return MockResponse(
                {"choices": [{"message": {"content": '{"contactRoles": []}'}}]}
            )

    monkeypatch.setattr(
        "src.providers.api_provider.build_opener",
        lambda *args: MockOpener(),
    )

    provider = APIProvider(
        api_url="https://openrouter.ai/api/v1/chat/completions",
        model="test-model",
    )

    provider.enrich(
        EnrichmentRequest(
            website_url="https://example.com",
            extracted_emails=[],
        )
    )

    assert captured["payload"]["reasoning"] == {"enabled": False}
    assert "reasoning_effort" not in captured["payload"]


def test_ollama_disables_reasoning(monkeypatch):
    captured = {}

    class MockOpener:
        def open(self, http_request, timeout):
            captured["payload"] = json.loads(http_request.data.decode("utf-8"))
            return MockResponse(
                {"choices": [{"message": {"content": '{"contactRoles": []}'}}]}
            )

    monkeypatch.setattr(
        "src.providers.api_provider.build_opener",
        lambda *args: MockOpener(),
    )

    provider = APIProvider(
        api_url="http://localhost:11434/v1/chat/completions",
        model="test-model",
    )

    provider.enrich(
        EnrichmentRequest(
            website_url="https://example.com",
            extracted_emails=[],
        )
    )

    assert captured["payload"]["reasoning_effort"] == "none"
    assert "reasoning" not in captured["payload"]
