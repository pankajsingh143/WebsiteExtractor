"""Input contract for standalone and upstream Apify dataset execution."""

from dataclasses import dataclass
from typing import Any

from src.extractor import normalize_url


@dataclass(frozen=True)
class WebsiteInput:
    """Normalized website input with optional upstream lineage."""

    original_url: str
    normalized_url: str
    source_record_id: str | None = None


def resolve_input_mode(actor_input: dict[str, Any]) -> str:
    """Resolve execution mode and reject missing or ambiguous inputs."""

    if not isinstance(actor_input, dict):
        raise ValueError("Actor input must be a JSON object.")

    start_urls = actor_input.get("startUrls") or []
    dataset_id = actor_input.get("datasetId") or ""

    if not isinstance(start_urls, list):
        raise ValueError("startUrls must be a list.")

    if not isinstance(dataset_id, str):
        raise ValueError("datasetId must be a string.")

    has_start_urls = bool(start_urls)
    has_dataset_id = bool(dataset_id.strip())

    if has_start_urls and has_dataset_id:
        raise ValueError(
            "Ambiguous input: provide either startUrls or datasetId, not both."
        )

    if not has_start_urls and not has_dataset_id:
        raise ValueError(
            "Missing input: provide startUrls for standalone mode "
            "or datasetId for integration mode."
        )

    return "standalone" if has_start_urls else "integration"


def validate_enrichment_config(actor_input: dict[str, Any]) -> None:
    """Validate LLM configuration only when enrichment is enabled."""

    if not actor_input.get("enableEnrichment", False):
        return

    api_url = actor_input.get("llmApiUrl")
    model = actor_input.get("llmModel")

    if not isinstance(api_url, str) or not api_url.strip():
        raise ValueError("AI enrichment is enabled but llmApiUrl is missing.")

    if not isinstance(model, str) or not model.strip():
        raise ValueError("AI enrichment is enabled but llmModel is missing.")

    parsed_url = api_url.strip()

    if not parsed_url.startswith(("https://", "http://")):
        raise ValueError("llmApiUrl must be a valid HTTP or HTTPS endpoint URL.")


def _normalize_website_url(raw_url: str) -> str:
    """Normalize a website URL and add HTTPS when no scheme is supplied."""

    original_url = raw_url.strip()
    normalized_url = normalize_url(original_url)

    if not normalized_url.startswith(("http://", "https://")):
        normalized_url = normalize_url("https://" + normalized_url)

    return normalized_url


def build_standalone_inputs(start_urls: list[Any]) -> list[WebsiteInput]:
    """Convert standalone URL entries into normalized website inputs."""

    if not isinstance(start_urls, list):
        raise ValueError("startUrls must be a list.")

    websites = []

    for index, entry in enumerate(start_urls):
        if isinstance(entry, dict):
            raw_url = entry.get("url")
        else:
            raw_url = entry

        if not isinstance(raw_url, str) or not raw_url.strip():
            raise ValueError(
                f"Invalid startUrls entry at index {index}: URL is missing."
            )

        websites.append(
            WebsiteInput(
                original_url=raw_url.strip(),
                normalized_url=_normalize_website_url(raw_url),
            )
        )

    return websites


def build_integration_inputs(
    records: list[dict[str, Any]],
    url_field: str = "url",
    max_input_records: int = 100,
) -> list[WebsiteInput]:
    """Normalize upstream dataset records while preserving source lineage."""

    if not isinstance(records, list):
        raise ValueError("Upstream dataset records must be a list.")

    if not isinstance(url_field, str) or not url_field.strip():
        raise ValueError("urlField must be a non-empty string.")

    if (
        isinstance(max_input_records, bool)
        or not isinstance(max_input_records, int)
        or max_input_records < 1
    ):
        raise ValueError("maxInputRecords must be a positive integer.")

    websites = []

    for index, record in enumerate(records[:max_input_records]):
        if not isinstance(record, dict):
            raise ValueError(
                f"Invalid upstream record at index {index}: expected an object."
            )

        raw_url = record.get(url_field)

        if not isinstance(raw_url, str) or not raw_url.strip():
            raise ValueError(
                f"Invalid upstream record at index {index}: "
                f"field '{url_field}' must contain a non-empty URL."
            )

        source_record_id = record.get("id")

        if source_record_id is not None:
            source_record_id = str(source_record_id)

        websites.append(
            WebsiteInput(
                original_url=raw_url.strip(),
                normalized_url=_normalize_website_url(raw_url),
                source_record_id=source_record_id,
            )
        )

    return websites
