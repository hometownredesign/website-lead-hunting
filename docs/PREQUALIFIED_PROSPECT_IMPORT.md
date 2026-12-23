# Prequalified prospect import and enrichment

This workflow stages the authoritative 69-site external Website Quality Report shortlist without running normal discovery or visual assessment. It performs read-only contact enrichment from each homepage and up to two same-site Contact/About/Team pages.

## Source and account boundary

The Yahoo GitHub repository remains the lead-hunting source of truth. This Hometown Redesign repository contains a read-only mirror of the 69-row list for processing; the importer never edits that source file. If the Yahoo source changes, refresh the Hometown mirror deliberately before importing again. Website POC and content-post work remain in the Hometown Redesign GitHub account.

## Run

In Actions, select **Import and enrich prequalified prospects** on branch `prequalified-import`. Keep `source_ref` set to `experiment/website-quality-report-import`. Leave enrichment enabled for contact extraction; `skip_enrichment` is an import-only staging run.

The workflow validates exactly 69 unique URLs. Outputs are committed only to the private operations repository at `imports/website-quality-report-69/`. Contact values are not stored in the public repository or its artifact; the seven-day artifact contains only aggregate counts and a source hash.

## Outputs

- `PREQUALIFIED_PROSPECTS.csv`: source metadata, external technical score, contact values and evidence URLs, plus explicit prequalified/not-visually-assessed status.
- `CONTACT_ENRICHMENT_QUEUE.csv`: review queue for missing or incomplete contact evidence.
- `IMPORT_REPORT.json`: source hash, row count, enrichment status counts, and scoring guardrails.

Business-name candidates from `og:site_name` or page title are suggestions, not verified business names. Email and phone values include source-page URLs. A named person is included only when visible text explicitly connects a name to an owner/founder/executive role. No forms are submitted.

## Scoring boundary

The external `technical_problem_score` is preserved separately. The importer leaves `score`, `average_factor_points_json`, `provisional_outcome`, and `final_outcome` blank and marks internal visual assessment as `not_assessed`. It does not modify either provider's High/Medium CSV or master scorecards. The private prequalified CSV is the intermediary dataset for a later explicit downstream adapter.

## Safety and limits

Requests are read-only, capped at three pages per prospect, eight-second timeouts, and 1 MB response bodies. DNS must resolve only to public IP addresses; redirects must remain on the same normalized host. Cross-site and non-public targets are blocked. TLS, DNS, timeout, and HTTP errors are recorded as enrichment statuses, not treated as proof that a business is closed. Automated extraction can miss JavaScript-only or image-based details; verify source URLs before outreach.
