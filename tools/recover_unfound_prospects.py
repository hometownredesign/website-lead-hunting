#!/usr/bin/env python3
"""Bounded second-pass recovery for prospects whose first-pass enrichment found nothing.

Search results are unverified evidence candidates only. No outreach is sent and no internal
visual scores, factor JSON, or High/Medium classifications are created or modified.
"""
import argparse
import csv
import json
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from tools.import_prequalified_prospects import enrich


class SearchResults(HTMLParser):
    """Parse DuckDuckGo HTML and Lite result anchors without assuming a fixed nesting layout."""
    TITLE_CLASSES = {"result__a", "result-link"}
    SNIPPET_CLASSES = {"result__snippet", "result-snippet"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.current = None
        self.capture_tag = None
        self.capture_kind = None
        self.buffer = []

    @staticmethod
    def _classes(attrs):
        return set((dict(attrs).get("class") or "").split())

    def _flush(self):
        if self.current:
            title = " ".join(self.current.get("title", "").split())
            url = self.current.get("url", "").strip()
            if title and url:
                self.current["title"] = title
                self.current["url"] = unwrap_result_url(url)
                if self.current["url"].startswith(("http://", "https://")):
                    self.items.append(self.current)
            self.current = None

    def handle_starttag(self, tag, attrs):
        classes = self._classes(attrs)
        attrs_map = dict(attrs)
        if classes & self.TITLE_CLASSES:
            self._flush()
            self.current = {"title": "", "url": attrs_map.get("href", ""), "snippet": ""}
            self.capture_tag, self.capture_kind, self.buffer = tag, "title", []
        elif self.current and classes & self.SNIPPET_CLASSES:
            self.capture_tag, self.capture_kind, self.buffer = tag, "snippet", []

    def handle_data(self, data):
        if self.capture_tag:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        if self.capture_tag == tag:
            value = " ".join(" ".join(self.buffer).split())
            if self.current and self.capture_kind:
                self.current[self.capture_kind] = value
            self.capture_tag, self.capture_kind, self.buffer = None, None, []

    def close(self):
        super().close()
        self._flush()


def unwrap_result_url(value):
    """Unwrap DuckDuckGo redirect URLs while preserving ordinary result URLs."""
    try:
        parts = urlsplit(value)
        if parts.hostname and parts.hostname.endswith("duckduckgo.com"):
            target = parse_qs(parts.query).get("uddg", [""])[0]
            if target:
                return target
        return value
    except Exception:
        return value


def parse_search_html(raw):
    parser = SearchResults()
    parser.feed(raw)
    parser.close()
    # Deduplicate by destination URL, retaining the first result and its snippet.
    seen, results = set(), []
    for item in parser.items:
        url = item["url"]
        if url not in seen:
            seen.add(url)
            results.append(item)
    return results


def search_web(query):
    """POST to DDG's no-JS HTML endpoint, then Lite as a bounded fallback."""
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Content-Type": "application/x-www-form-urlencoded",
        "Origin": "https://html.duckduckgo.com",
        "Referer": "https://html.duckduckgo.com/",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "same-origin",
        "Upgrade-Insecure-Requests": "1",
    }
    outcomes = []
    for label, endpoint in (
        ("html", "https://html.duckduckgo.com/html/"),
        ("lite", "https://lite.duckduckgo.com/lite/"),
    ):
        try:
            data = urlencode({"q": query, "kl": "us-en", "kp": "1"}).encode()
            req = Request(endpoint, data=data, headers={**headers, "Referer": endpoint})
            with urlopen(req, timeout=15) as response:
                raw = response.read(750000).decode("utf-8", errors="replace")
            hits = parse_search_html(raw)
            outcomes.append(f"{label}:ok:{len(hits)}")
            if hits:
                return hits[:8], " | ".join(outcomes)
            lowered = raw.lower()
            if "anomaly-modal" in lowered or "select all squares" in lowered or "captcha" in lowered:
                outcomes[-1] = f"{label}:blocked_or_captcha"
        except HTTPError as exc:
            outcomes.append(f"{label}:http_{exc.code}")
        except Exception as exc:
            outcomes.append(f"{label}:{type(exc).__name__}:{str(exc)[:100]}")
        time.sleep(0.4)
    return [], " | ".join(outcomes)


def not_found_rows(rows, expected=17):
    selected = [r for r in rows if (r.get("contact_status") or "").strip().lower() == "not_found"]
    urls = [(r.get("website_url") or "").strip().lower() for r in selected]
    if len(selected) != expected or len(set(urls)) != expected:
        raise ValueError(f"Expected exactly {expected} unique not_found prospects; found {len(selected)} rows / {len(set(urls))} unique URLs")
    return selected


def url_variants(value):
    parts = urlsplit(value if "://" in value else "https://" + value)
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    out = []
    for item in [value, "https://" + host, "https://www." + host, "http://" + host, "http://www." + host]:
        if item and item not in out:
            out.append(item)
    return out[:4]


def recover(row, previous):
    website, location, retries = row.get("website_url", ""), row.get("location", ""), []
    for candidate in url_variants(website):
        result = enrich({"lead_website": candidate, "lead_city": location})
        retries.append(result)
        if result.get("email") or result.get("phone"):
            break
    best = next((x for x in retries if x.get("email") or x.get("phone")), retries[-1] if retries else {})
    domain = (urlsplit(website if "://" in website else "https://" + website).hostname or "").removeprefix("www.")
    directory, statuses = [], []
    for query in [f'"{domain}" "{location}" business contact', f'"{domain}" phone email']:
        hits, status = search_web(query)
        statuses.append(status)
        for hit in hits:
            hit["query"] = query
            directory.append(hit)
        time.sleep(0.8)
    seen, unique = set(), []
    for hit in directory:
        key = hit.get("url", "")
        if key and key not in seen:
            seen.add(key)
            unique.append(hit)
    found = bool(best.get("email") or best.get("phone"))
    status = "website_retry_found" if found else "directory_candidates_found" if unique else "still_unresolved"
    result = {
        "source_index": row.get("source_index", ""), "location": location, "website_url": website,
        "prior_fetch_statuses": previous.get("fetch_statuses", ""), "recovery_status": status,
        "retry_business_name_candidate": best.get("business_name_candidate", ""),
        "retry_email_candidate": best.get("email", ""), "retry_email_source_url": best.get("ContactSource", ""),
        "retry_phone_candidate": best.get("phone", ""), "retry_phone_source_url": best.get("phone_source_url", ""),
        "retry_contact_name_candidate": best.get("contact_name", "n/a"),
        "retry_contact_name_source_url": best.get("contact_name_source_url", ""),
        "retry_pages_inspected": best.get("pages_inspected", ""),
        "retry_fetch_statuses": " | ".join(x.get("fetch_statuses", "") for x in retries),
        "directory_result_count": len(unique), "directory_search_statuses": " | ".join(statuses),
        "manual_review_required": "true",
    }
    return result, unique


def run(queue_path, prospects_path, outdir):
    with queue_path.open(encoding="utf-8-sig", newline="") as f:
        queue = list(csv.DictReader(f))
    with prospects_path.open(encoding="utf-8-sig", newline="") as f:
        prospects = list(csv.DictReader(f))
    selected = not_found_rows(queue)
    by_url = {(r.get("website_url") or "").strip().lower(): r for r in prospects}
    if any((r.get("website_url") or "").strip().lower() not in by_url for r in selected):
        raise ValueError("A not_found queue URL is missing from PREQUALIFIED_PROSPECTS.csv")
    outdir.mkdir(parents=True, exist_ok=True)
    recovery, evidence = [], []
    for row in selected:
        key = (row.get("website_url") or "").strip().lower()
        result, hits = recover(row, by_url[key])
        recovery.append(result)
        for n, hit in enumerate(hits, 1):
            evidence.append({
                "source_index": row.get("source_index", ""), "website_url": row.get("website_url", ""),
                "location": row.get("location", ""), "result_number": n, "result_title": hit.get("title", ""),
                "result_url": hit.get("url", ""), "result_snippet": hit.get("snippet", ""),
                "search_query": hit.get("query", ""), "evidence_status": "unverified_search_candidate",
            })
    def write(name, records):
        if records:
            with (outdir / name).open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(records[0]))
                writer.writeheader()
                writer.writerows(records)
    write("RECOVERY_QUEUE.csv", recovery)
    write("RECOVERY_SEARCH_EVIDENCE.csv", evidence)
    counts = {s: sum(r["recovery_status"] == s for r in recovery) for s in sorted({r["recovery_status"] for r in recovery})}
    report = {
        "input_not_found_rows": len(selected), "unique_sites_processed": len(recovery),
        "recovery_status_counts": counts, "directory_search_results": len(evidence),
        "verified_contacts_created": 0, "internal_visual_assessments_created": 0,
        "internal_scores_created": 0, "high_medium_csv_modified": False,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "policy": "Website retry evidence and directory search results are candidates for manual verification only. Original import and internal scoring files are not modified.",
    }
    (outdir / "RECOVERY_REPORT.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--queue", type=Path, required=True)
    parser.add_argument("--prospects", type=Path, required=True)
    parser.add_argument("--outdir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.queue, args.prospects, args.outdir), indent=2))


if __name__ == "__main__":
    main()
