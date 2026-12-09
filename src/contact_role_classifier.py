"""Deterministic email-role classification from explicit mailbox aliases."""

import re

from src.providers.base import EnrichmentRequest, EnrichmentResult


# Match complete local-part tokens, not arbitrary substrings. This keeps
# addresses such as "supporting@example.com" from being labelled as support.
ROLE_ALIASES = {
    "support": (
        ("support",),
        ("help",),
        ("helpdesk",),
        ("help", "desk"),
        ("customer", "care"),
        ("customer", "service"),
        ("customerservice",),
        ("technical", "support"),
    ),
    "sales": (
        ("sales",),
        ("businessdevelopment",),
        ("business", "development"),
        ("commercial",),
    ),
    "careers": (
        ("career",),
        ("careers",),
        ("jobs",),
        ("recruitment",),
        ("recruiting",),
        ("hr",),
        ("humanresources",),
        ("human", "resources"),
    ),
    "partnerships": (
        ("partner",),
        ("partnership",),
        ("partnerships",),
        ("alliances",),
    ),
    "other": (
        ("press",),
        ("media",),
        ("publicrelations",),
        ("public", "relations"),
        ("investorrelations",),
        ("investor", "relations"),
    ),
}


def _local_part_tokens(email: str) -> tuple[str, ...]:
    """Return normalized, separator-delimited tokens from an email local part."""
    local_part = email.rsplit("@", 1)[0].casefold()
    return tuple(token for token in re.split(r"[^a-z0-9]+", local_part) if token)


def _contains_alias(tokens: tuple[str, ...], alias: tuple[str, ...]) -> bool:
    """Check for an exact token or contiguous token sequence."""
    width = len(alias)
    return any(tokens[index:index + width] == alias
               for index in range(len(tokens) - width + 1))


def classify_email_role(email: str) -> str | None:
    """Return a role only when the mailbox alias unambiguously signals one.

    None means the alias is ambiguous or generic; callers should retain
    page-context classification when available, otherwise use "general".
    """
    if not isinstance(email, str) or "@" not in email:
        return None

    tokens = _local_part_tokens(email)
    if not tokens:
        return None

    matched_roles = {
        role
        for role, aliases in ROLE_ALIASES.items()
        if any(_contains_alias(tokens, alias) for alias in aliases)
    }

    return next(iter(matched_roles)) if len(matched_roles) == 1 else None


def apply_deterministic_email_roles(
    result: EnrichmentResult,
    request: EnrichmentRequest,
) -> EnrichmentResult:
    """Fill unclassified roles from explicit mailbox aliases.

    A role already validated against page text takes precedence over an
    email-pattern inference. Every extracted email remains in the output.
    """
    existing_roles = {}
    for item in result.contact_roles:
        if not isinstance(item, dict):
            continue
        email = item.get("email")
        role = item.get("role")
        if isinstance(email, str) and isinstance(role, str):
            existing_roles[email] = role

    evidence = dict(result.evidence) if isinstance(result.evidence, dict) else {}
    contact_evidence = evidence.get("contactRoles")
    if not isinstance(contact_evidence, list):
        contact_evidence = []
    else:
        contact_evidence = list(contact_evidence)

    evidence_keys = {
        (item.get("email"), item.get("role"), item.get("evidenceType"))
        for item in contact_evidence
        if isinstance(item, dict)
    }

    contact_roles = []
    for email in request.extracted_emails:
        role = existing_roles.get(email, "general")

        # Only fill general/unclassified results. Explicit, validated page
        # evidence is stronger than an inference from the mailbox name.
        if role == "general":
            inferred_role = classify_email_role(email)
            if inferred_role:
                role = inferred_role
                evidence_key = (email, inferred_role, "email_pattern")
                if evidence_key not in evidence_keys:
                    contact_evidence.append(
                        {
                            "email": email,
                            "role": inferred_role,
                            "evidenceType": "email_pattern",
                            "sourceText": email,
                        }
                    )
                    evidence_keys.add(evidence_key)

        contact_roles.append({"email": email, "role": role})

    if contact_evidence:
        evidence["contactRoles"] = contact_evidence
    else:
        evidence.pop("contactRoles", None)

    return EnrichmentResult(
        business_name=result.business_name,
        description=result.description,
        industry=result.industry,
        services=list(result.services),
        contact_roles=contact_roles,
        evidence=evidence,
    )
