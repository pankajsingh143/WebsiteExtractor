#!/usr/bin/env python3
"""Sequential WebsiteExtractor benchmark runner using isolated Apify local storage."""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "storage/key_value_stores/default/INPUT.json"
DEFAULT_CONFIG = ROOT / "benchmarks/websites.json"
RESULTS_ROOT = ROOT / "benchmarks/results"


def slug(value):
    return re.sub(r"[^A-Za-z0-9]+", "_", value).strip("_") or "website"


def read_dataset(folder):
    records = []
    if not folder.exists():
        return records
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {".json", ".jsonl"}:
            continue
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            continue
        if path.suffix.lower() == ".jsonl":
            records.extend(json.loads(line) for line in raw.splitlines() if line.strip())
        else:
            value = json.loads(raw)
            records.extend(value if isinstance(value, list) else [value])
    return [item for item in records if isinstance(item, dict)]


def metrics_for(records):
    summary_record = next((r for r in records if r.get("recordType") == "summary"), {})
    results = summary_record.get("results") or {}
    summary = next(iter(results.values()), {})
    enrichment = summary.get("enrichment") or {}
    page_records = [r for r in records if r.get("recordType") == "page"]

    emails, phones, socials = set(), set(), set()
    for record in records:
        emails.update(record.get("emails") or [])
        phones.update(record.get("phones") or [])
        socials.update(record.get("socialLinks") or [])

    evidence = enrichment.get("evidence") or {}
    evidence_count = 0
    for value in evidence.values() if isinstance(evidence, dict) else []:
        if isinstance(value, dict) and value.get("sourceUrl") and value.get("sourceText"):
            evidence_count += 1
        elif isinstance(value, list):
            evidence_count += sum(
                1 for item in value
                if isinstance(item, dict) and item.get("sourceUrl") and item.get("sourceText")
            )

    return {
        "pages_crawled": summary.get("pagesCrawled", len(page_records)),
        "emails_count": len(emails),
        "phones_count": len(phones),
        "social_links_count": len(socials),
        "business_name": enrichment.get("business_name"),
        "description": enrichment.get("description"),
        "industry": enrichment.get("industry"),
        "services_count": len(enrichment.get("services") or []),
        "contact_roles_count": len(enrichment.get("contact_roles") or []),
        "evidence_items_count": evidence_count,
        "emails": sorted(emails),
        "phones": sorted(phones),
        "social_links": sorted(socials),
        "services": enrichment.get("services") or [],
    }


def run_site(site, template, output_root, timeout):
    name, url = site["name"], site["url"]
    site_dir = output_root / slug(name)
    site_dir.mkdir(parents=True, exist_ok=True)
    run_input = dict(template)
    run_input["startUrls"] = [{"url": url}]
    started = time.monotonic()
    status, error, records = "success", None, []

    # A fresh local-storage directory isolates INPUT and dataset for each site.
    # It is deleted after the run, so the LLM key is not retained in results.
    with tempfile.TemporaryDirectory(prefix="websiteextractor_benchmark_") as tmp:
        storage = Path(tmp)
        input_dir = storage / "key_value_stores/default"
        input_dir.mkdir(parents=True)
        (input_dir / "INPUT.json").write_text(
            json.dumps(run_input, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        env = os.environ.copy()
        env["APIFY_LOCAL_STORAGE_DIR"] = str(storage)
        try:
            proc = subprocess.run(
                ["apify", "run"], cwd=ROOT, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, timeout=timeout, check=False,
            )
            (site_dir / "run.log").write_text(proc.stdout or "", encoding="utf-8")
            if proc.returncode:
                status = "failed"
                error = f"apify run exited with code {proc.returncode}"
            records = read_dataset(storage / "datasets/default")
            if status == "success" and not records:
                status, error = "no_dataset", "Run completed but default dataset was empty."
        except subprocess.TimeoutExpired as exc:
            status, error = "timeout", f"Exceeded {timeout} seconds."
            output = exc.stdout or ""
            if isinstance(output, bytes):
                output = output.decode("utf-8", errors="replace")
            (site_dir / "run.log").write_text(output, encoding="utf-8")
        except FileNotFoundError:
            status, error = "failed", "apify command not found; activate the project environment."
        except Exception as exc:
            status, error = "failed", f"{type(exc).__name__}: {exc}"

    elapsed = round(time.monotonic() - started, 2)
    (site_dir / "dataset.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    result = {
        "website": name, "url": url, "status": status,
        "duration_seconds": elapsed, "error": error, **metrics_for(records),
    }
    (site_dir / "metrics.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[{status.upper():9}] {name}: {result['pages_crawled']} pages, {elapsed}s"
          + (f" — {error}" if error else ""))
    return result


def main():
    parser = argparse.ArgumentParser(description="Benchmark WebsiteExtractor against a fixed website list.")
    parser.add_argument("--site", help="Run one site by a case-insensitive name substring.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--timeout", type=int, default=900, help="Maximum seconds per site.")
    args = parser.parse_args()

    if not args.input.is_file():
        print(f"Input not found: {args.input}", file=sys.stderr)
        print("Expected storage/key_value_stores/default/INPUT.json.", file=sys.stderr)
        return 2
    if not args.config.is_file():
        print(f"Website list not found: {args.config}", file=sys.stderr)
        return 2

    try:
        template = json.loads(args.input.read_text(encoding="utf-8"))
        websites = json.loads(args.config.read_text(encoding="utf-8")).get("websites", [])
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Cannot read configuration: {exc}", file=sys.stderr)
        return 2

    if args.site:
        websites = [s for s in websites if args.site.lower() in s["name"].lower()]
    if not websites:
        print("No websites selected. Check --site or websites.json.", file=sys.stderr)
        return 2

    stamp = datetime.now().astimezone().strftime("%Y-%m-%d_%H%M%S")
    output_root = RESULTS_ROOT / stamp
    output_root.mkdir(parents=True, exist_ok=True)
    print(f"Running {len(websites)} website(s); isolated temporary storage per run.")
    results = [run_site(site, template, output_root, args.timeout) for site in websites]

    (output_root / "benchmark.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    columns = [
        "website", "url", "status", "duration_seconds", "pages_crawled",
        "emails_count", "phones_count", "social_links_count", "business_name",
        "industry", "services_count", "contact_roles_count", "evidence_items_count", "error",
    ]
    with (output_root / "benchmark.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)

    passed = sum(r["status"] == "success" for r in results)
    print(f"Finished: {passed}/{len(results)} successful. Results: {output_root}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
