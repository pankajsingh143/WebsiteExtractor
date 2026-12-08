import re
from urllib.parse import urljoin, urlparse, urldefrag
from tldextract import TLDExtract

import phonenumbers
from bs4 import BeautifulSoup

EMAIL_RE = re.compile(r"(?i)(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

SOCIAL_HOSTS = (
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "x.com",
    "twitter.com",
    "youtube.com",
)
SKIP_EXTENSIONS = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".svg",
    ".webp",
    ".pdf",
    ".zip",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".mp4",
    ".mp3",
    ".css",
    ".js",
)
# Contact and support pages are the highest-value crawl targets for this Actor.
CONTACT_PRIORITY_HINTS = (
    "contact",
    "contact-us",
    "contactus",
    "get-in-touch",
    "reach-us",
    "customer-care",
    "customer-service",
    "help",
    "enquiry",
    "inquiry",
)

TEAM_PRIORITY_HINTS = (
    "support",
    "team",
    "leadership",
    "management",
    "sales",
    "locations",
    "office",
    "offices",
)

HIGH_PRIORITY_HINTS = (
    "about",
    "about-us",
    "who-we-are",
    "our-story",
    "company",
)

MEDIUM_PRIORITY_HINTS = (
    "products",
    "product",
    "services",
    "solutions",
    "business",
)

LOW_PRIORITY_HINTS = (
    "news",
    "media",
    "careers",
    "investors",
)

LOW_PRIORITY_EXCLUSIONS = (
    "privacy",
    "cookie",
    "terms",
    "disclaimer",
    "policy",
    "legal",
    "refund",
    "return",
    "shipping",
    "campaign",
    "promotion",
)
MAX_ENRICHMENT_TEXT_CHARS = (
    40000  # Limit text length for enrichment to avoid excessive API usage.
)


def normalize_url(url: str) -> str:
    """Normalize URL formatting for consistent crawling and deduplication."""
    url = url.strip()

    # Extract destination from a Markdown link.
    match = re.fullmatch(
        r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
        url,
    )
    if match:
        url = match.group(2)

    url = url.strip("<>").strip()
    url, _fragment = urldefrag(url)

    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return url

    # Collapse repeated slashes in the path, without changing the scheme.
    path = re.sub(r"/{2,}", "/", parsed.path)

    # Preserve query parameters; they may identify distinct pages.
    return parsed._replace(path=path).geturl()


def normalize_social_url(url: str) -> str:
    """Canonicalize social profile URLs for stable deduplication."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    for domain in SOCIAL_HOSTS:
        if host == domain or host.endswith("." + domain):
            host = domain
            break

    path = re.sub(r"/{2,}", "/", parsed.path).rstrip("/")

    # YouTube channel IDs are case-sensitive. Preserve the ID exactly while
    # normalizing the route; handles and other supported profile slugs are
    # case-insensitive and can safely be lowercased.
    parts = [part for part in path.split("/") if part]
    if host == "youtube.com" and len(parts) == 2 and parts[0].lower() == "channel":
        path = "/channel/" + parts[1]
    else:
        path = path.lower()

    return parsed._replace(
        netloc=host,
        path=path,
        params="",
        query="",
        fragment="",
    ).geturl()


def is_social_profile_url(url: str) -> bool:
    """Accept profile/channel URLs and reject individual social content URLs."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    for domain in SOCIAL_HOSTS:
        if host == domain or host.endswith("." + domain):
            host = domain
            break

    parts = [part for part in parsed.path.split("/") if part]
    lowered = [part.lower() for part in parts]

    if host in {"x.com", "twitter.com"}:
        reserved = {
            "home",
            "explore",
            "search",
            "notifications",
            "messages",
            "settings",
            "i",
            "intent",
            "share",
            "hashtag",
        }
        return (
            len(parts) == 1
            and lowered[0] not in reserved
            and not lowered[0].startswith("@")
        )

    if host == "linkedin.com":
        return len(parts) == 2 and lowered[0] in {"company", "showcase"}

    if host == "instagram.com":
        reserved = {
            "p",
            "reel",
            "reels",
            "stories",
            "explore",
            "accounts",
            "direct",
            "about",
            "developer",
        }
        return len(parts) == 1 and lowered[0] not in reserved

    if host == "facebook.com":
        reserved = {
            "posts",
            "photos",
            "videos",
            "reel",
            "reels",
            "watch",
            "story.php",
            "permalink.php",
            "events",
            "groups",
            "share",
        }
        if not parts:
            return False
        if lowered[0] in reserved or lowered[0].endswith(".php"):
            return False
        return len(parts) == 1 or (len(parts) == 2 and lowered[1] in {"about", "info"})

    if host == "youtube.com":
        if len(parts) == 1 and lowered[0].startswith("@"):
            return True
        return len(parts) == 2 and lowered[0] in {"channel", "user", "c"}

    return False


_domain_extractor = TLDExtract(suffix_list_urls=())


def normalize_phone(candidate: str, region: str = "IN") -> str | None:
    try:
        parsed = phonenumbers.parse(candidate, region)

        if phonenumbers.is_possible_number(parsed) and phonenumbers.is_valid_number(
            parsed
        ):
            return phonenumbers.format_number(
                parsed,
                phonenumbers.PhoneNumberFormat.E164,
            )
    except phonenumbers.NumberParseException:
        pass

    return None


def same_domain(url: str, base_host: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    base_host = base_host.lower()

    if not host or not base_host:
        return False

    extracted_host = _domain_extractor(host)
    extracted_base = _domain_extractor(base_host)

    return (
        extracted_host.domain == extracted_base.domain
        and extracted_host.suffix == extracted_base.suffix
        and bool(extracted_host.suffix)
    )


def extract_contacts(html: str, page_url: str):
    soup = BeautifulSoup(html, "html.parser")
    emails = set(EMAIL_RE.findall(soup.get_text(" ", strip=True)))
    phones = set()
    socials = set()
    links = []

    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        lower = href.lower()

        if lower.startswith("mailto:"):
            candidate = href[7:].split("?")[0].strip()
            if candidate:
                emails.add(candidate)

        elif lower.startswith("tel:"):
            candidate = href[4:].split("?")[0].strip()
            normalized = normalize_phone(candidate)
            if normalized:
                phones.add(normalized)

        else:
            absolute = normalize_url(urljoin(page_url, href))
            host = (urlparse(absolute).hostname or "").lower()

            if any(
                host == domain or host.endswith("." + domain) for domain in SOCIAL_HOSTS
            ):
                if is_social_profile_url(absolute):
                    socials.add(normalize_social_url(absolute))

            elif absolute.startswith(("http://", "https://")) and same_domain(
                absolute, urlparse(page_url).hostname or ""
            ):
                path = urlparse(absolute).path.lower()
                if not any(path.endswith(ext) for ext in SKIP_EXTENSIONS):
                    links.append(absolute)

    # Parse phone-like strings from visible text.
    text = soup.get_text(" ", strip=True)

    for match in re.findall(
        r"(?<!\w)(?:\+\d[\d\s().-]{6,}\d|\(\d{2,4}\)[\d\s.-]{5,}\d)",
        text,
    ):
        candidate = re.sub(r"\s+", " ", match).strip()

        try:
            parsed = phonenumbers.parse(candidate, None)
            if phonenumbers.is_possible_number(parsed) and phonenumbers.is_valid_number(
                parsed
            ):
                phones.add(
                    phonenumbers.format_number(
                        parsed,
                        phonenumbers.PhoneNumberFormat.E164,
                    )
                )
        except phonenumbers.NumberParseException:
            continue

    title = soup.title.get_text(" ", strip=True) if soup.title else None

    # Prepare bounded text evidence for business enrichment.
    evidence_soup = BeautifulSoup(html, "html.parser")

    for element in evidence_soup(
        ["script", "style", "noscript", "svg", "iframe", "nav", "footer"]
    ):
        element.decompose()

    enrichment_text = evidence_soup.get_text(" ", strip=True)
    enrichment_text = re.sub(r"\s+", " ", enrichment_text).strip()
    enrichment_text = enrichment_text[:4000]

    return {
        "emails": sorted(e.lower() for e in emails if len(e) <= 254),
        "phones": sorted(phones),
        "socialLinks": sorted(socials),
        "internalLinks": links,
        "title": title,
        "enrichmentText": enrichment_text,
    }


def prioritize_links(links, page_url, base_host):
    unique = []
    seen = set()

    for link in links:
        if not same_domain(link, base_host):
            continue

        parsed = urlparse(link)

        if parsed.scheme not in ("http", "https"):
            continue

        key = normalize_url(link)

        if key not in seen:
            seen.add(key)
            unique.append(key)

    def score(url):
        path = urlparse(url).path.lower().strip("/")
        # Tokenize the path so hints match meaningful URL segments, including
        # common hyphenated forms such as /contact-us/ and /customer-care/.
        path_tokens = set(re.split(r"[/_-]+", path))
        path_text = path.replace("_", "-")

        def matches(hints):
            return any(hint in path_text or hint in path_tokens for hint in hints)

        # Legal/policy pages stay at the bottom even if their path contains
        # another generic keyword.
        if matches(LOW_PRIORITY_EXCLUSIONS):
            priority = 6
        elif matches(CONTACT_PRIORITY_HINTS):
            priority = 0
        elif matches(TEAM_PRIORITY_HINTS):
            priority = 1
        elif matches(HIGH_PRIORITY_HINTS):
            priority = 2
        elif matches(MEDIUM_PRIORITY_HINTS):
            priority = 3
        elif matches(LOW_PRIORITY_HINTS):
            priority = 5
        else:
            priority = 4

        return (priority, len(path))

    return sorted(unique, key=score)
