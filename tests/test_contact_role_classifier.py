from src.contact_role_classifier import (
    apply_deterministic_email_roles,
    classify_email_role,
)
from src.enricher import Enricher
from src.providers.base import (
    EnrichmentProvider,
    EnrichmentRequest,
    EnrichmentResult,
)


def test_support_alias_is_classified_deterministically():
    assert classify_email_role("support@akshayakalpa.org") == "support"


def test_aliases_support_separators_and_plus_addressing():
    assert classify_email_role("customer.care+india@example.com") == "support"
    assert classify_email_role("help-desk@example.com") == "support"
    assert classify_email_role("business_development@example.com") == "sales"


def test_generic_and_partial_word_aliases_remain_unclassified():
    assert classify_email_role("info@example.com") is None
    assert classify_email_role("contact@example.com") is None
    assert classify_email_role("supporting@example.com") is None


def test_conflicting_role_aliases_remain_unclassified():
    assert classify_email_role("sales-support@example.com") is None


def test_deterministic_role_evidence_is_marked_as_email_pattern():
    request = EnrichmentRequest(
        website_url="https://example.com",
        extracted_emails=["support@example.com", "info@example.com"],
    )

    result = apply_deterministic_email_roles(EnrichmentResult(), request)

    assert result.contact_roles == [
        {"email": "support@example.com", "role": "support"},
        {"email": "info@example.com", "role": "general"},
    ]
    assert result.evidence["contactRoles"] == [
        {
            "email": "support@example.com",
            "role": "support",
            "evidenceType": "email_pattern",
            "sourceText": "support@example.com",
        }
    ]


def test_validated_page_context_takes_precedence_over_email_alias():
    from src.enrichment_validator import validate_enrichment

    source_text = "For sales enquiries, contact support@example.com."
    request = EnrichmentRequest(
        website_url="https://example.com",
        extracted_emails=["support@example.com"],
        pages=[
            {
                "url": "https://example.com/contact",
                "text": source_text,
            }
        ],
    )
    result = EnrichmentResult(
        contact_roles=[{"email": "support@example.com", "role": "sales"}],
        evidence={
            "contactRoles": [
                {
                    "email": "support@example.com",
                    "role": "sales",
                    "sourceUrl": "https://example.com/contact",
                    "sourceText": source_text,
                }
            ]
        },
    )

    validated = validate_enrichment(result, request)
    merged = apply_deterministic_email_roles(validated, request)

    assert merged.contact_roles == [
        {"email": "support@example.com", "role": "sales"},
    ]
    assert merged.evidence["contactRoles"][0]["sourceUrl"] == (
        "https://example.com/contact"
    )


class FailingProvider(EnrichmentProvider):
    @property
    def provider_name(self):
        return "test"

    def enrich(self, request):
        raise RuntimeError("simulated provider failure")


def test_provider_failure_still_classifies_clear_email_aliases():
    enricher = Enricher(enabled=True, provider=FailingProvider())
    request = EnrichmentRequest(
        website_url="https://example.com",
        extracted_emails=["support@example.com", "info@example.com"],
    )

    result = enricher.enrich(request)

    assert result.contact_roles == [
        {"email": "support@example.com", "role": "support"},
        {"email": "info@example.com", "role": "general"},
    ]


def test_deterministic_classification_never_changes_extracted_email_set():
    request = EnrichmentRequest(
        website_url="https://example.com",
        extracted_emails=[
            "sales@example.com",
            "support@example.com",
            "info@example.com",
        ],
    )

    result = apply_deterministic_email_roles(EnrichmentResult(), request)

    assert [item["email"] for item in result.contact_roles] == (
        request.extracted_emails
    )
