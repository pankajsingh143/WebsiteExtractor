import pytest

from src.input_contract import (
    build_integration_inputs,
    build_standalone_inputs,
    resolve_input_mode,
)


def test_resolve_standalone_mode():
    actor_input = {"startUrls": [{"url": "https://example.com"}]}

    assert resolve_input_mode(actor_input) == "standalone"


def test_resolve_integration_mode():
    actor_input = {"datasetId": "upstream-dataset-123"}

    assert resolve_input_mode(actor_input) == "integration"


def test_missing_input_raises_error():
    with pytest.raises(ValueError, match="Missing input"):
        resolve_input_mode({})


def test_ambiguous_input_raises_error():
    actor_input = {
        "startUrls": [{"url": "https://example.com"}],
        "datasetId": "upstream-dataset-123",
    }

    with pytest.raises(ValueError, match="Ambiguous input"):
        resolve_input_mode(actor_input)


def test_build_standalone_inputs():
    result = build_standalone_inputs([{"url": "https://example.com"}])

    assert len(result) == 1
    assert result[0].original_url == "https://example.com"
    assert result[0].normalized_url == "https://example.com"
    assert result[0].source_record_id is None


def test_build_integration_inputs_preserves_lineage():
    result = build_integration_inputs(
        records=[
            {
                "id": "record-101",
                "url": "https://example.org",
                "company": "Example Ltd",
            }
        ]
    )

    assert len(result) == 1
    assert result[0].original_url == "https://example.org"
    assert result[0].normalized_url == "https://example.org"
    assert result[0].source_record_id == "record-101"


def test_build_integration_inputs_supports_custom_url_field():
    result = build_integration_inputs(
        records=[{"website": "https://example.org"}],
        url_field="website",
    )

    assert result[0].normalized_url == "https://example.org"


def test_build_integration_inputs_respects_max_records():
    result = build_integration_inputs(
        records=[
            {"url": "https://one.example"},
            {"url": "https://two.example"},
        ],
        max_input_records=1,
    )

    assert len(result) == 1


def test_build_integration_inputs_rejects_missing_url():
    with pytest.raises(ValueError, match="must contain a non-empty URL"):
        build_integration_inputs([{"company": "Example Ltd"}])
