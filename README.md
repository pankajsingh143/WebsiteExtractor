# Website Contact & Business Information Extractor

Find publicly available contact information on websites—without manually checking every page.

**Website Contact & Business Information Extractor** crawls a website and its relevant internal pages to discover publicly listed email addresses, phone numbers, and social media profiles.

Enter a website URL, choose your crawl limit, and let the Actor do the work.

---

## What can it find?

- 📧 **Email addresses** – emails publicly displayed on the website
- 📞 **Phone numbers** – phone numbers found in page content and contact links
- 🌐 **Social media profiles** – links to LinkedIn, Facebook, Instagram, X/Twitter, YouTube, and other supported social platforms
- 📄 **Website pages** – the pages visited and their extraction results

All discovered contacts are collected from publicly accessible website content.

## How to use

WebsiteExtractor defines two input modes: standalone and integration.

### 1. Standalone mode

Use standalone mode to crawl websites directly.

Provide website URLs through the **Start URLs** field.

Example:

```json
{
  "startUrls": [
    { "url": "https://www.example.com" },
    { "url": "https://www.example.org" }
  ]
}
```

### 2. Integration input contract

The integration contract supports identifying an upstream Apify dataset through `datasetId`.

Example upstream dataset records:

```json
[
  {
    "url": "https://www.example.com",
    "company": "Example Ltd",
    "id": "source-record-001"
  },
  {
    "url": "https://www.example.org",
    "company": "Example Organisation",
    "id": "source-record-002"
  }
]
```

Integration configuration:

| Input | Description | Default |
|---|---|---|
| `datasetId` | Upstream Apify dataset ID | None |
| `urlField` | Record field containing the website URL | `url` |
| `maxInputRecords` | Maximum upstream records to accept | `100` |

The input contract preserves the source record ID when available, original URL and normalized URL in its integration input model.

**Current limitation:** The integration input contract is defined, but upstream dataset reading and execution are not yet implemented. This capability will be introduced in a subsequent release.

### 3. Configure crawl settings

Configure the following settings for standalone execution:

- **Max pages:** Maximum pages visited per website.
- **Request timeout:** Maximum time to wait for each website request.
- **Enable AI enrichment:** Optionally enrich extracted business information using an OpenAI-compatible LLM endpoint.

When AI enrichment is enabled, provide the LLM API URL and model. An API key is optional if your endpoint does not require authentication.

### 4. Run the Actor

For standalone mode, click **Start** to begin crawling.

The Actor visits the starting page and prioritizes relevant internal pages, such as Contact and About pages.

### 5. Explore your results

Review the results in the Apify Dataset. You can inspect information discovered on individual pages and the consolidated contact summary.

### Input validation

Only one input mode can be selected at a time:

- Provide `startUrls` for standalone mode.
- Provide `datasetId` for integration mode.
- Providing both or neither results in a validation error.

WebsiteExtractor always enforces robots.txt rules and applies its existing URL safety checks. It does not provide a customer-configurable robots.txt bypass.

---

## What you'll get

Results are organized to make them easy to review and use.

### Contact information

| Field | Description |
|---|---|
| Emails | Email addresses discovered on the website |
| Phones | Phone numbers found during crawling |
| Social links | Social media profile URLs |

### Website information

| Field | Description |
|---|---|
| Website URL | Original website submitted |
| Page URL | Specific page where information was found |
| Page title | Title of the visited page |
| Status code | HTTP response status |
| Error | Any error encountered while processing the page |

### Consolidated summary

At the end of the crawl, the Actor also provides a summary for each website containing:

- Total pages crawled
- Unique email addresses
- Unique phone numbers
- Unique social profile links

Duplicates are removed from the consolidated contact summary.

---

## Who can use it?

**Sales & Business Development**

Discover publicly listed contact information when researching prospective businesses.

**Marketing Professionals**

Collect website contact details to support research and outreach planning.

**Small Businesses & Freelancers**

Find contact information on websites without manually navigating multiple pages.

**Researchers**

Gather publicly available contact information as part of website and business research.

**Recruiters**

Explore company websites to locate publicly listed contact channels.

---

## Simple, lightweight & transparent

- No API key required for the extraction process
- No AI-generated contact information
- Extracts information from website content rather than inventing contacts
- Crawls internal pages of the same website
- Prioritizes relevant pages for contact discovery
- Consolidates duplicate contacts in the final summary
- Uses crawl limits to help control execution

---

## Important limitations

- The Actor can only find information that is publicly accessible and present on the pages it visits.
- Not every website publishes email addresses or phone numbers.
- Some websites may block automated requests or limit access.
- Email addresses and phone numbers are **not independently verified** for accuracy or active status.
- The Actor does not guarantee that all contacts on a website will be discovered.
- It does not bypass authentication, CAPTCHAs, paywalls, or other access restrictions.
- Results depend on website structure, content, accessibility, and the configured page limit.

---

## Responsible use

Use this Actor responsibly and only on websites you are authorized to access.

Respect website terms of service, robots.txt instructions, applicable privacy laws, and data-protection requirements. Contact information should be used for legitimate purposes. This Actor is not intended for indiscriminate harvesting of personal information or spam.

---

## Get started

Enter a website URL, set your page limit, and start discovering publicly available business contact information.

**Less manual browsing. More organized contact research.**