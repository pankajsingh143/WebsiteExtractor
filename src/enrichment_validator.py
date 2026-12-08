"""Validate LLM business enrichment against deterministic scraped evidence."""

from apify import Actor

from src.providers.base import EnrichmentRequest, EnrichmentResult

ROLE_EVIDENCE_TERMS = {
    "sales": (
        "sales",
        "business development",
        "commercial team",
        "request a quote",
        "get a quote",
        "quotation",
    ),
    "support": (
        "support",
        "help desk",
        "helpdesk",
        "service desk",
        "customer care",
        "customer service",
        "consumer services",
        "technical assistance",
        "customer support",
    ),
    "careers": (
        "career",
        "careers",
        "jobs",
        "job opportunities",
        "recruitment",
        "recruiting",
        "human resources",
        "hr team",
        "vacancies",
    ),
    "partnerships": (
        "partnership",
        "partnerships",
        "partner",
        "alliances",
    ),
    "other": (
        "media",
        "press",
        "public relations",
        "investor relations",
    ),
}


ALLOWED_ROLES = {
    "sales",
    "support",
    "careers",
    "general",
    "partnerships",
    "other",
}

MAX_BUSINESS_NAME_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 1000
MAX_INDUSTRY_LENGTH = 120
MAX_SERVICE_LENGTH = 200


def _get_valid_page_text(
    source_url: object,
    source_text: object,
    request: EnrichmentRequest,
) -> bool:
    """Check that evidence is an exact excerpt from a supplied page."""

    if not isinstance(source_url, str) or not isinstance(source_text, str):
        return False

    if not source_url.strip() or not source_text.strip():
        return False

    for page in request.pages:
        if not isinstance(page, dict):
            continue
        if page.get("url") != source_url:
            continue

        page_text = page.get("text")

        if isinstance(page_text, str) and source_text in page_text:
            return True

    return False


def _validate_field(
    value: object,
    field_evidence: object,
    request: EnrichmentRequest,
    max_length: int,
) -> tuple[str | None, dict | None]:
    """Accept a business field only when its evidence is verifiable."""

    if not isinstance(value, str):
        return None, None

    value = value.strip()

    if not value or len(value) > max_length:
        return None, None

    if not isinstance(field_evidence, dict):
        return None, None

    source_url = field_evidence.get("sourceUrl")
    source_text = field_evidence.get("sourceText")

    if not _get_valid_page_text(source_url, source_text, request):
        return None, None

    return value, {
        "sourceUrl": source_url,
        "sourceText": source_text,
    }


def _validate_services(
    services: object,
    service_evidence: object,
    request: EnrichmentRequest,
) -> tuple[list[str], list[dict]]:
    """Validate each service against its own source-page evidence."""

    if not isinstance(services, list):
        return [], []

    if not isinstance(service_evidence, list):
        return [], []

    evidence_by_service = {}

    for item in service_evidence:
        if not isinstance(item, dict):
            continue

        service = item.get("service")
        source_url = item.get("sourceUrl")
        source_text = item.get("sourceText")

        if not isinstance(service, str):
            continue

        service = service.strip()

        if not service or len(service) > MAX_SERVICE_LENGTH:
            continue

        if not _get_valid_page_text(source_url, source_text, request):
            continue

        evidence_by_service[service] = {
            "service": service,
            "sourceUrl": source_url,
            "sourceText": source_text,
        }

    validated_services = []
    validated_evidence = []

    for service in services:
        if not isinstance(service, str):
            continue

        service = service.strip()

        if not service or service in validated_services:
            continue

        evidence = evidence_by_service.get(service)

        if evidence is None:
            continue

        validated_services.append(service)
        validated_evidence.append(evidence)

    return validated_services, validated_evidence


def _validate_contact_roles(
    contact_roles: object,
    contact_evidence: object,
    request: EnrichmentRequest,
) -> tuple[list[dict], list[dict]]:
    """Validate contact classifications against exact crawled-page evidence."""

    if not isinstance(contact_roles, list):
        contact_roles = []

    if not isinstance(contact_evidence, list):
        contact_evidence = []

    evidence_by_email = {}

    for item in contact_evidence:
        if not isinstance(item, dict):
            continue

        email = item.get("email")
        role = item.get("role")
        source_url = item.get("sourceUrl")
        source_text = item.get("sourceText")

        if not isinstance(email, str) or not isinstance(role, str):
            continue

        if role not in ROLE_EVIDENCE_TERMS:
            continue

        if not _get_valid_page_text(source_url, source_text, request):
            continue

        normalized_text = source_text.casefold()

        if not any(term in normalized_text for term in ROLE_EVIDENCE_TERMS[role]):
            continue

        evidence_by_email[email] = {
            "email": email,
            "role": role,
            "sourceUrl": source_url,
            "sourceText": source_text,
        }

    roles_by_email = {}

    for contact in contact_roles:
        if not isinstance(contact, dict):
            continue

        email = contact.get("email")
        role = contact.get("role", "general")

        if not isinstance(email, str):
            continue

        if email not in request.extracted_emails:
            continue

        if email in roles_by_email:
            continue

        if role == "general":
            roles_by_email[email] = "general"
            continue

        if role not in ROLE_EVIDENCE_TERMS:
            roles_by_email[email] = "general"
            continue

        evidence = evidence_by_email.get(email)

        if evidence and evidence["role"] == role:
            roles_by_email[email] = role
        else:
            roles_by_email[email] = "general"

    validated_roles = []
    validated_evidence = []

    for email in request.extracted_emails:
        if not isinstance(email, str):
            continue

        role = roles_by_email.get(email, "general")

        validated_roles.append(
            {
                "email": email,
                "role": role,
            }
        )

        if role != "general":
            evidence = evidence_by_email.get(email)
            if evidence and evidence["role"] == role:
                validated_evidence.append(evidence)

    return validated_roles, validated_evidence


def validate_enrichment(
    result: EnrichmentResult,
    request: EnrichmentRequest,
) -> EnrichmentResult:
    """Validate AI output while preserving deterministic extracted emails."""

    raw_evidence = result.evidence if isinstance(result.evidence, dict) else {}

    contact_roles, contact_roles_evidence = _validate_contact_roles(
        result.contact_roles,
        raw_evidence.get("contactRoles"),
        request,
    )

    business_name, business_name_evidence = _validate_field(
        result.business_name,
        raw_evidence.get("businessName"),
        request,
        MAX_BUSINESS_NAME_LENGTH,
    )

    description, description_evidence = _validate_field(
        result.description,
        raw_evidence.get("description"),
        request,
        MAX_DESCRIPTION_LENGTH,
    )

    industry, industry_evidence = _validate_field(
        result.industry,
        raw_evidence.get("industry"),
        request,
        MAX_INDUSTRY_LENGTH,
    )

    services, services_evidence = _validate_services(
        result.services,
        raw_evidence.get("services"),
        request,
    )

    validated_evidence = {}

    if business_name_evidence:
        validated_evidence["businessName"] = business_name_evidence

    if description_evidence:
        validated_evidence["description"] = description_evidence

    if industry_evidence:
        validated_evidence["industry"] = industry_evidence

    if services_evidence:
        validated_evidence["services"] = services_evidence

    if contact_roles_evidence:
        validated_evidence["contactRoles"] = contact_roles_evidence

    return EnrichmentResult(
        business_name=business_name,
        description=description,
        industry=industry,
        services=services,
        contact_roles=contact_roles,
        evidence=validated_evidence,
    )
