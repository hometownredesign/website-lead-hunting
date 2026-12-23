#!/usr/bin/env python3
"""Directory-only second recovery for the 14 prospects still unresolved after website retries."""
import argparse
import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from tools.recover_unfound_prospects import search_web

EXPECTED_REMAINING = 14
NEW_COLUMNS = [
    "directory_recovery_status",
    "directory_search_result_count",
    "directory_search_evidence",
    "directory_search_review_required",
]


def select_remaining(rows, expected=EXPECTED_REMAINING):
    selected = [r for r in rows if (r.get("recovery_status") or "").strip() == "still_unresolved"]
    urls = [(r.get("website_url") or "").strip().lower() for r in selected]
    if len(selected) != expected or len(set(urls)) != expected:
        raise ValueError(
            f"Expected exactly {expected} unique still_unresolved sites; "
            f"found {len(selected)} rows / {len(set(urls))} unique URLs"
        )
    return selected


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path, rows, fieldnames=None):
    if not rows:
        return
    fields = fieldnames or list(rows[0])
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def run(recovery_queue_path, prospects_path, outdir):
    queue = read_csv(recovery_queue_path)
    prospects = read_csv(prospects_path)
    selected = select_remaining(queue)
    by_url = {(r.get("website_url") or "").strip().lower(): r for r in prospects}
    if any((r.get("website_url") or "").strip().lower() not in by_url for r in selected):
        raise ValueError("A remaining recovery URL is missing from the enriched prospects CSV")

    headers = list(prospects[0]) if prospects else []
    for column in NEW_COLUMNS:
        if column not in headers:
            headers.append(column)

    evidence, summaries = [], []
    for row in selected:
        website = row.get("website_url", "")
        location = row.get("location", "")
        domain = website.split("://", 1)[-1].split("/", 1)[0].lower()
        domain = domain[4:] if domain.startswith("www.") else domain
        queries = [
            f'"{domain}" "{location}" contact phone email',
            f'"{domain}" "{location}" business directory',
            f'"{domain}" owner contact address phone',
        ]
        site_hits, statuses = [], []
        for query in queries:
            hits, status = search_web(query)
            statuses.append(status)
            for hit in hits:
                hit["query"] = query
                site_hits.append(hit)
            time.sleep(0.8)

        unique, seen = [], set()
        for hit in site_hits:
            url = hit.get("url", "")
            if url and url not in seen:
                seen.add(url)
                unique.append(hit)

        status = "directory_candidates_found" if unique else "directory_search_no_results"
        evidence_payload = [
            {"title": h.get("title", ""), "url": h.get("url", ""),
             "snippet": h.get("snippet", ""), "query": h.get("query", ""),
             "evidence_status": "unverified_search_candidate"}
            for h in unique
        ]
        summaries.append({
            "source_index": row.get("source_index", ""), "location": location,
            "website_url": website, "recovery_status": status,
            "directory_result_count": len(unique), "directory_search_statuses": " | ".join(statuses),
            "manual_review_required": "true",
        })
        for number, hit in enumerate(unique, 1):
            evidence.append({
                "source_index": row.get("source_index", ""), "website_url": website,
                "location": location, "result_number": number, "result_title": hit.get("title", ""),
                "result_url": hit.get("url", ""), "result_snippet": hit.get("snippet", ""),
                "search_query": hit.get("query", ""), "evidence_status": "unverified_search_candidate",
            })

        prospect = by_url[website.strip().lower()]
        prospect["directory_recovery_status"] = status
        prospect["directory_search_result_count"] = str(len(unique))
        prospect["directory_search_evidence"] = json.dumps(evidence_payload, ensure_ascii=False, separators=(",", ":"))
        prospect["directory_search_review_required"] = "true"

    outdir.mkdir(parents=True, exist_ok=True)
    write_csv(outdir / "PREQUALIFIED_PROSPECTS.csv", prospects, headers)
    write_csv(outdir / "DIRECTORY_RECOVERY_QUEUE.csv", summaries)
    write_csv(outdir / "DIRECTORY_SEARCH_EVIDENCE.csv", evidence)
    counts = {s: sum(r["recovery_status"] == s for r in summaries)
              for s in sorted({r["recovery_status"] for r in summaries})}
    report = {
        "input_still_unresolved_rows": len(selected),
        "unique_sites_processed": len(summaries),
        "directory_recovery_status_counts": counts,
        "directory_search_results": len(evidence),
        "verified_contacts_created": 0,
        "email_or_phone_fields_populated": 0,
        "internal_visual_assessments_created": 0,
        "internal_scores_created": 0,
        "high_medium_csv_modified": False,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "policy": "Directory results are unverified research candidates. No email, phone, named contact, or business identity is promoted into verified contact fields. All 14 records require manual review.",
    }
    (outdir / "DIRECTORY_RECOVERY_REPORT.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--recovery-queue", type=Path, required=True)
    parser.add_argument("--prospects", type=Path, required=True)
    parser.add_argument("--outdir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.recovery_queue, args.prospects, args.outdir), indent=2))


if __name__ == "__main__":
    main()
