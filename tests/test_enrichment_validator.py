from src.enrichment_validator import validate_enrichment
from src.providers.base import EnrichmentRequest, EnrichmentResult


def test_validator_rejects_business_enrichment_without_page_evidence():
    request = EnrichmentRequest(
        website_url="https://acmecloud.io",
        extracted_emails=["sales@acmecloud.io"],
    )

    result = EnrichmentResult(
        business_name="Invented Company",
        description="Invented description",
        industry="Healthcare",
        services=["Invented service"],
        contact_roles=[
            {"email": "sales@acmecloud.io", "role": "sales"},
        ],
    )

    validated = validate_enrichment(result, request)

    assert validated.business_name is None
    assert validated.description is None
    assert validated.industry is None
    assert validated.services == []
    assert validated.evidence == {}


def test_validator_accepts_business_fields_with_valid_evidence():
    page_text = (
        "Acme Cloud provides cloud infrastructure and managed IT services "
        "to businesses across India."
    )

    request = EnrichmentRequest(
        website_url="https://acmecloud.io",
        extracted_emails=["sales@acmecloud.io"],
        pages=[
            {
                "url": "https://acmecloud.io/about",
                "title": "About Acme Cloud",
                "text": page_text,
            }
        ],
    )

    result = EnrichmentResult(
        business_name="Acme Cloud",
        description="Provides cloud infrastructure and managed IT services.",
        industry="Cloud Computing",
        services=["Managed IT services"],
        contact_roles=[
            {"email": "sales@acmecloud.io", "role": "sales"},
        ],
        evidence={
            "businessName": {
                "sourceUrl": "https://acmecloud.io/about",
                "sourceText": "Acme Cloud",
            },
            "description": {
                "sourceUrl": "https://acmecloud.io/about",
                "sourceText": ("provides cloud infrastructure and managed IT services"),
            },
            "industry": {
                "sourceUrl": "https://acmecloud.io/about",
                "sourceText": "cloud infrastructure",
            },
            "services": [
                {
                    "service": "Managed IT services",
                    "sourceUrl": "https://acmecloud.io/about",
                    "sourceText": "managed IT services",
                }
            ],
        },
    )

    validated = validate_enrichment(result, request)

    assert validated.business_name == "Acme Cloud"
    assert validated.description == (
        "Provides cloud infrastructure and managed IT services."
    )
    assert validated.industry == "Cloud Computing"
    assert validated.services == ["Managed IT services"]

    assert validated.evidence["businessName"]["sourceUrl"] == (
        "https://acmecloud.io/about"
    )
    assert len(validated.evidence["services"]) == 1


def test_validator_rejects_fabricated_source_url():
    request = EnrichmentRequest(
        website_url="https://acmecloud.io",
        pages=[
            {
                "url": "https://acmecloud.io/about",
                "text": "Acme Cloud provides IT services.",
            }
        ],
    )

    result = EnrichmentResult(
        business_name="Acme Cloud",
        evidence={
            "businessName": {
                "sourceUrl": "https://fake-site.com/about",
                "sourceText": "Acme Cloud",
            }
        },
    )

    validated = validate_enrichment(result, request)

    assert validated.business_name is None
    assert validated.evidence == {}


def test_validator_rejects_evidence_not_present_in_page():
    request = EnrichmentRequest(
        website_url="https://acmecloud.io",
        pages=[
            {
                "url": "https://acmecloud.io/about",
                "text": "Acme Cloud provides IT services.",
            }
        ],
    )

    result = EnrichmentResult(
        business_name="Acme Cloud",
        evidence={
            "businessName": {
                "sourceUrl": "https://acmecloud.io/about",
                "sourceText": "Acme Cloud is a healthcare company.",
            }
        },
    )

    validated = validate_enrichment(result, request)

    assert validated.business_name is None
    assert validated.evidence == {}


def test_validator_accepts_only_individually_supported_services():
    request = EnrichmentRequest(
        website_url="https://acmecloud.io",
        pages=[
            {
                "url": "https://acmecloud.io/services",
                "text": ("We provide cloud migration and managed IT services."),
            }
        ],
    )

    result = EnrichmentResult(
        services=[
            "Cloud migration",
            "Managed IT services",
            "Cybersecurity consulting",
        ],
        evidence={
            "services": [
                {
                    "service": "Cloud migration",
                    "sourceUrl": "https://acmecloud.io/services",
                    "sourceText": "cloud migration",
                },
                {
                    "service": "Managed IT services",
                    "sourceUrl": "https://acmecloud.io/services",
                    "sourceText": "managed IT services",
                },
                {
                    "service": "Cybersecurity consulting",
                    "sourceUrl": "https://acmecloud.io/services",
                    "sourceText": "advanced cybersecurity consulting",
                },
            ]
        },
    )

    validated = validate_enrichment(result, request)

    assert validated.services == [
        "Cloud migration",
        "Managed IT services",
    ]

    assert len(validated.evidence["services"]) == 2


def test_validator_accepts_valid_contact_roles():
    sales_text = "For sales enquiries, contact sales@acmecloud.io."
    support_text = "For technical support, contact support@acmecloud.io."

    request = EnrichmentRequest(
        website_url="https://acmecloud.io",
        extracted_emails=[
            "sales@acmecloud.io",
            "support@acmecloud.io",
        ],
        pages=[
            {
                "url": "https://acmecloud.io/contact",
                "text": f"{sales_text} {support_text}",
            }
        ],
    )

    result = EnrichmentResult(
        contact_roles=[
            {"email": "sales@acmecloud.io", "role": "sales"},
            {"email": "support@acmecloud.io", "role": "support"},
        ],
        evidence={
            "contactRoles": [
                {
                    "email": "sales@acmecloud.io",
                    "role": "sales",
                    "sourceUrl": "https://acmecloud.io/contact",
                    "sourceText": sales_text,
                },
                {
                    "email": "support@acmecloud.io",
                    "role": "support",
                    "sourceUrl": "https://acmecloud.io/contact",
                    "sourceText": support_text,
                },
            ]
        },
    )

    validated = validate_enrichment(result, request)

    assert validated.contact_roles == [
        {"email": "sales@acmecloud.io", "role": "sales"},
        {"email": "support@acmecloud.io", "role": "support"},
    ]


def test_validator_defaults_invalid_roles_to_general():
    request = EnrichmentRequest(
        website_url="https://example.com",
        extracted_emails=["info@example.com"],
    )

    result = EnrichmentResult(
        contact_roles=[
            {"email": "info@example.com", "role": "ceo"},
        ],
    )

    validated = validate_enrichment(result, request)

    assert validated.contact_roles == [
        {"email": "info@example.com", "role": "general"},
    ]


def test_validator_never_adds_or_removes_extracted_emails():
    request = EnrichmentRequest(
        website_url="https://example.com",
        extracted_emails=[
            "info@example.com",
            "support@example.com",
        ],
    )

    result = EnrichmentResult(
        contact_roles=[
            {"email": "info@example.com", "role": "sales"},
            {"email": "fake@example.com", "role": "support"},
        ],
    )

    validated = validate_enrichment(result, request)

    assert validated.contact_roles == [
        {"email": "info@example.com", "role": "general"},
        {"email": "support@example.com", "role": "general"},
    ]

    assert [
        item["email"] for item in validated.contact_roles
    ] == request.extracted_emails
