import json
from pathlib import Path

from jsonschema import Draft7Validator

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / ".actor" / "dataset_schema.json"


def load_validator():
    with SCHEMA_PATH.open(encoding="utf-8") as file:
        actor_schema = json.load(file)

    fields_schema = actor_schema["fields"]
    Draft7Validator.check_schema(fields_schema)

    return Draft7Validator(fields_schema)


def test_dataset_schema_is_valid():
    validator = load_validator()
    assert validator is not None


def test_page_record_matches_schema():
    validator = load_validator()

    record = {
        "recordType": "page",
        "startUrl": "https://example.com",
        "pageUrl": "https://example.com",
        "statusCode": 200,
    }

    validator.validate(record)


def test_summary_without_enrichment_matches_schema():
    validator = load_validator()

    record = {
        "recordType": "summary",
        "results": {
            "https://example.com": {
                "pagesCrawled": 1,
                "uniqueEmails": ["info@example.com"],
                "uniquePhones": [],
                "uniqueSocialLinks": [],
            }
        },
    }

    validator.validate(record)


def test_summary_with_enrichment_matches_schema():
    validator = load_validator()

    record = {
        "recordType": "summary",
        "results": {
            "https://example.com": {
                "pagesCrawled": 1,
                "uniqueEmails": ["info@example.com"],
                "uniquePhones": [],
                "uniqueSocialLinks": [],
                "enrichment": {
                    "business_name": "Example Cloud",
                    "description": "Cloud services provider",
                    "industry": "Technology",
                    "services": ["Cloud consulting"],
                    "contact_roles": [
                        {
                            "email": "info@example.com",
                            "role": "general",
                        }
                    ],
                    "evidence": {
                        "businessName": {
                            "sourceUrl": "https://example.com",
                            "sourceText": "Example Cloud provides cloud services.",
                        },
                        "description": {
                            "sourceUrl": "https://example.com",
                            "sourceText": "Example Cloud provides cloud services.",
                        },
                        "industry": {
                            "sourceUrl": "https://example.com",
                            "sourceText": "Example Cloud provides cloud services.",
                        },
                        "services": [
                            {
                                "service": "Cloud consulting",
                                "sourceUrl": "https://example.com",
                                "sourceText": "We offer cloud consulting.",
                            }
                        ],
                    },
                },
            }
        },
    }

    validator.validate(record)


def test_summary_with_null_enrichment_matches_schema():
    validator = load_validator()

    record = {
        "recordType": "summary",
        "results": {
            "https://example.com": {
                "pagesCrawled": 1,
                "uniqueEmails": [],
                "uniquePhones": [],
                "uniqueSocialLinks": [],
                "enrichment": None,
            }
        },
    }

    validator.validate(record)
