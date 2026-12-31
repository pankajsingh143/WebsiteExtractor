import asyncio
import json
import ipaddress
import socket
from urllib.parse import urlparse, urljoin
from urllib.robotparser import RobotFileParser
from src.enricher import Enricher
from src.providers.base import EnrichmentRequest
from src.input_contract import (
    resolve_input_mode,
    validate_enrichment_config,
)

REGIONAL_PATH_PREFIXES = {
    "us",
    "uk",
    "in",
    "ae",
    "au",
    "ca",
    "sg",
    "nz",
    "de",
    "fr",
    "es",
    "it",
    "jp",
    "kr",
    "br",
    "mx",
    "za",
}


def is_regional_redirect(original_url: str, final_url: str) -> bool:
    """Return True when a redirect lands on a country/region-specific path.

    This is a conservative signal, not a claim that the destination is wrong.
    """
    original = urlparse(original_url)
    final = urlparse(final_url)
    original_host = (original.hostname or "").lower()
    final_host = (final.hostname or "").lower()
    # Ignore routine www/non-www canonicalization; flag only a country-coded
    # subdomain or an explicit country/region path.
    if original_host != final_host:
        first_label = final_host.split(".")[0]
        if first_label in REGIONAL_PATH_PREFIXES:
            return True
    final_parts = [part.lower() for part in final.path.split("/") if part]
    original_parts = [part.lower() for part in original.path.split("/") if part]
    return bool(
        final_parts
        and final_parts[0] in REGIONAL_PATH_PREFIXES
        and (not original_parts or original_parts[0] != final_parts[0])
    )


import httpx
from apify import Actor

from src.extractor import (
    extract_contacts,
    normalize_url,
    prioritize_links,
    same_domain,
)


def validate_public_host(url: str) -> None:
    """Reject literal/private or locally resolving hosts to reduce SSRF risk."""
    parsed = urlparse(url)
    host = parsed.hostname
    if not host:
        raise ValueError("URL has no hostname")
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            raise ValueError(
                "Private, loopback or non-public IP addresses are not allowed"
            )
        return
    except ValueError as exc:
        if "not allowed" in str(exc):
            raise
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, None)}
        if not addresses or any(
            not ipaddress.ip_address(addr).is_global for addr in addresses
        ):
            raise ValueError("Hostname resolves to a non-public IP address")
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve hostname: {host}") from exc


async def robots_allowed(client, url, user_agent, cache):
    """Check robots.txt and fail closed when its rules cannot be verified."""

    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"

    if robots_url not in cache:
        parser = RobotFileParser()
        parser.set_url(robots_url)

        try:
            response = await client.get(robots_url)

            if response.status_code == 404:
                # No robots.txt file published.
                parser.parse(["User-agent: *", "Allow: /"])

            elif response.status_code == 200:
                parser.parse(response.text.splitlines())

            else:
                # Unknown, restricted or unavailable robots policy.
                parser.parse(["User-agent: *", "Disallow: /"])

        except httpx.HTTPError:
            # Cannot verify robots policy: do not crawl.
            parser.parse(["User-agent: *", "Disallow: /"])

        cache[robots_url] = parser

    return cache[robots_url].can_fetch(user_agent, url)


MAX_ENRICHMENT_PAGES = 2
MAX_ENRICHMENT_TOTAL_CHARS = 6000
MAX_ENRICHMENT_PAGE_CHARS = 2500


def build_enrichment_pages(pages):
    """Select relevant, bounded page evidence for business enrichment."""

    def priority(page):
        path = urlparse(page["url"]).path.lower().strip("/")

        if not path:
            return 0

        if any(term in path for term in ("about", "company", "who-we-are")):
            return 1

        if any(
            term in path for term in ("services", "products", "solutions", "what-we-do")
        ):
            return 2

        if any(term in path for term in ("team", "contact", "support")):
            return 3

        return 4

    selected = []
    remaining = MAX_ENRICHMENT_TOTAL_CHARS

    for page in sorted(pages, key=priority):
        if len(selected) >= MAX_ENRICHMENT_PAGES or remaining <= 0:
            break

        text = page.get("text", "").strip()

        if not text:
            continue

        text = text[: min(MAX_ENRICHMENT_PAGE_CHARS, remaining)]

        selected.append(
            {
                "url": page["url"],
                "title": page.get("title") or "",
                "text": text,
            }
        )

        remaining -= len(text)

    return selected


async def main():
    async with Actor:
        Actor.log.info("Actor started; checking local input")
        actor_input = await Actor.get_input()

        actor_input = actor_input or {}

        # Resolve and validate the execution contract before starting the crawl.
        input_mode = resolve_input_mode(actor_input)
        validate_enrichment_config(actor_input)

        if input_mode == "integration":
            raise ValueError(
                "Integration mode is not available yet. "
                "Upstream dataset reading will be supported in a subsequent release."
            )

        start_urls = actor_input.get("startUrls") or []

        Actor.log.info("Execution mode: %s", input_mode)
        Actor.log.info("Number of start URLs: %s", len(start_urls))

        max_pages = max(1, min(int(actor_input.get("maxPages", 10)), 30))
        timeout = max(5, min(int(actor_input.get("requestTimeoutSecs", 20)), 60))
        enable_enrichment = actor_input.get("enableEnrichment", False)
        llm_api_url = actor_input.get("llmApiUrl", "")
        llm_api_key = actor_input.get("llmApiKey")
        llm_model = actor_input.get("llmModel", "")
        llm_timeout = actor_input.get("llmTimeoutSecs", 60)
        respect_robots = True
        user_agent = actor_input.get(
            "userAgent", "WebsiteContactExtractor/1.0 (+https://apify.com)"
        )

        if not start_urls:
            raise ValueError("Input must contain at least one startUrls entry.")

        headers = {
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml",
        }
        limits = httpx.Limits(max_connections=5, max_keepalive_connections=2)
        robots_cache = {}
        summary = {}

        async with httpx.AsyncClient(
            headers=headers,
            timeout=timeout,
            follow_redirects=False,
            max_redirects=5,
            limits=limits,
        ) as client:
            for entry in start_urls:
                raw_url = entry.get("url") if isinstance(entry, dict) else str(entry)

                if not raw_url:
                    continue

                start_url = normalize_url(str(raw_url))

                if not start_url.startswith(("http://", "https://")):
                    start_url = normalize_url("https://" + start_url)
                Actor.log.info("Processing start URL: %s", start_url)
                parsed_start = urlparse(start_url)
                if not parsed_start.hostname:
                    Actor.log.warning("Skipping invalid URL: %s", raw_url)
                    continue

                try:
                    validate_public_host(start_url)
                except ValueError as exc:
                    Actor.log.warning("Skipping unsafe URL %s: %s", start_url, exc)
                    continue

                base_host = parsed_start.hostname.lower()
                queue = [start_url]
                visited = set()
                aggregate = {"emails": set(), "phones": set(), "socialLinks": set()}

                pages_done = 0
                enrichment_data = None
                enrichment_pages = []
                regional_redirects = []

                while queue and pages_done < max_pages:
                    page_url = queue.pop(0)
                    if page_url in visited:
                        continue
                    visited.add(page_url)
                    try:
                        validate_public_host(page_url)
                    except ValueError as exc:
                        Actor.log.warning(
                            "Skipping unsafe queued URL %s: %s",
                            page_url,
                            exc,
                        )
                        continue
                    if respect_robots:
                        allowed = await robots_allowed(
                            client, page_url, user_agent, robots_cache
                        )
                        Actor.log.info("Robots decision for %s: %s", page_url, allowed)

                        if not allowed:
                            Actor.log.info(
                                "Blocked by robots.txt; skipping %s", page_url
                            )
                            continue
                    try:
                        request_url = page_url
                        redirect_blocked = False
                        redirect_skipped = False

                        for _redirect in range(6):
                            try:
                                validate_public_host(request_url)
                            except ValueError as exc:
                                Actor.log.warning(
                                    "Unsafe request URL blocked: %s: %s",
                                    request_url,
                                    exc,
                                )
                                redirect_skipped = True
                                break
                            response = await client.get(request_url)

                            if response.status_code not in (301, 302, 303, 307, 308):
                                break

                            location = response.headers.get("location")
                            if not location:
                                break

                            redirect_url = normalize_url(urljoin(request_url, location))

                            if not same_domain(redirect_url, base_host):
                                Actor.log.warning(
                                    "External redirect blocked: %s -> %s",
                                    request_url,
                                    redirect_url,
                                )

                                await Actor.push_data(
                                    {
                                        "startUrl": start_url,
                                        "pageUrl": page_url,
                                        "statusCode": response.status_code,
                                        "error": "External redirect blocked",
                                        "redirectUrl": redirect_url,
                                        "emails": [],
                                        "phones": [],
                                        "socialLinks": [],
                                    }
                                )

                                redirect_blocked = True
                                break
                            try:
                                validate_public_host(redirect_url)
                            except ValueError as exc:
                                Actor.log.warning(
                                    "Unsafe redirect blocked: %s -> %s: %s",
                                    request_url,
                                    redirect_url,
                                    exc,
                                )
                                redirect_skipped = True
                                break

                            if respect_robots:
                                allowed = await robots_allowed(
                                    client, redirect_url, user_agent, robots_cache
                                )
                                Actor.log.info(
                                    "Robots decision for redirect destination %s: %s",
                                    redirect_url,
                                    allowed,
                                )

                                if not allowed:
                                    Actor.log.info(
                                        "Redirect destination blocked by robots.txt; skipping %s",
                                        redirect_url,
                                    )
                                    redirect_skipped = True
                                    break

                            request_url = redirect_url
                        else:
                            raise httpx.TooManyRedirects("Too many redirects")

                        if redirect_blocked or redirect_skipped:
                            continue
                        final_url = normalize_url(str(response.url))

                        if final_url != page_url:
                            visited.add(final_url)
                            if is_regional_redirect(page_url, final_url):
                                regional_redirects.append(
                                    {"from": page_url, "to": final_url}
                                )

                        content_type = response.headers.get("content-type", "").lower()

                        Actor.log.info(
                            "HTTP response for %s: status=%s, content_type=%s, final_url=%s",
                            page_url,
                            response.status_code,
                            content_type,
                            response.url,
                        )

                        if response.status_code >= 400:
                            Actor.log.warning(
                                "HTTP error while crawling %s: status=%s",
                                page_url,
                                response.status_code,
                            )
                            continue

                        if (
                            "text/html" not in content_type
                            and "application/xhtml+xml" not in content_type
                        ):
                            Actor.log.info(
                                "Skipping non-HTML response: %s (content_type=%s)",
                                page_url,
                                content_type,
                            )
                            continue

                        result = extract_contacts(response.text, str(response.url))

                        pages_done += 1
                        if enable_enrichment and result.get("enrichmentText"):
                            enrichment_pages.append(
                                {
                                    "url": str(response.url),
                                    "title": result.get("title") or "",
                                    "text": result["enrichmentText"],
                                }
                            )
                        for key in aggregate:
                            aggregate[key].update(result[key])

                        await Actor.push_data(
                            {
                                "startUrl": start_url,
                                "pageUrl": str(response.url),
                                "statusCode": response.status_code,
                                "title": result.get("title") or "",
                                "emails": result["emails"],
                                "phones": result["phones"],
                                "socialLinks": result["socialLinks"],
                                "error": None,
                            }
                        )
                        for link in prioritize_links(
                            result["internalLinks"], str(response.url), base_host
                        ):
                            if link not in visited and link not in queue:
                                queue.append(link)
                    except httpx.HTTPError as exc:
                        Actor.log.warning("Request failed for %s: %s", page_url, exc)
                        await Actor.push_data(
                            {
                                "startUrl": start_url,
                                "pageUrl": page_url,
                                "statusCode": None,
                                "error": str(exc)[:300],
                                "emails": [],
                                "phones": [],
                                "socialLinks": [],
                            }
                        )

                    # Be polite: low request rate, sequential crawling.
                    await asyncio.sleep(0.5)

                if enable_enrichment:
                    try:
                        enricher = Enricher(
                            enabled=True,
                            api_url=llm_api_url,
                            api_key=llm_api_key,
                            model=llm_model,
                            timeout=llm_timeout,
                        )

                        enrichment_data = enricher.enrich(
                            EnrichmentRequest(
                                website_url=start_url,
                                extracted_emails=sorted(aggregate["emails"]),
                                pages=build_enrichment_pages(enrichment_pages),
                            )
                        )

                    except Exception as exc:
                        Actor.log.warning(
                            "AI enrichment setup failed for %s: %s",
                            start_url,
                            exc,
                        )

                quality_flags = []
                if not any(aggregate.values()):
                    quality_flags.append("NO_CONTACTS_FOUND")
                if regional_redirects:
                    quality_flags.append("REGIONAL_REDIRECT")
                pending_pages = any(url not in visited for url in queue)
                if pages_done >= max_pages and pending_pages:
                    quality_flags.append("PAGE_LIMIT_REACHED")

                summary[start_url] = {
                    "pagesCrawled": pages_done,
                    "successfulPages": pages_done,
                    "uniqueEmails": sorted(aggregate["emails"]),
                    "uniquePhones": sorted(aggregate["phones"]),
                    "uniqueSocialLinks": sorted(aggregate["socialLinks"]),
                    "qualityFlags": quality_flags,
                    "regionalRedirects": regional_redirects,
                }

                if enable_enrichment:
                    summary[start_url]["enrichment"] = (
                        enrichment_data.__dict__ if enrichment_data else None
                    )

        await Actor.push_data({"recordType": "summary", "results": summary})


if __name__ == "__main__":
    asyncio.run(main())
