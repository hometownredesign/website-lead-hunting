# Recovery pass for unresolved 69-site prospects

This is a separate, manually dispatched second pass for the 17 prospects whose first-pass `contact_status` was `not_found`.

## Account and data boundaries

- Run from `hometownredesign/website-lead-hunting` under the Hometown Redesign GitHub account.
- Read first-pass data from the private `hometownredesign/website-lead-hunting-operations` repository, branch `git-chatgpt`.
- Yahoo remains the authoritative lead-hunting source of truth; this recovery pass does not modify the Yahoo source or its Hometown mirror.
- Results are written to `imports/website-quality-report-69-recovery/` in the private operations repository.
- Original first-pass outputs are never overwritten. No internal visual score, factor JSON, High/Medium file, or master scorecard is changed.

## Recovery method

1. Require exactly 17 unique `not_found` rows. If the queue count or URL uniqueness differs, stop rather than silently omitting or duplicating prospects.
2. Retry each official website using up to four HTTP/HTTPS and www/non-www URL variants. The existing importer enforces public-IP checks, same-host redirects, bounded page count, response size and timeout.
3. Search the public DuckDuckGo HTML results for domain + location + business/contact and domain + phone/email. Search-result titles, snippets and URLs are stored as unverified leads for manual review; they are not treated as verified contact facts.
4. Store retry candidates, source URLs, fetch statuses and directory evidence in private CSV outputs. No forms are submitted and no outreach is sent.

## Outputs

- `RECOVERY_QUEUE.csv`: one row per unresolved site, retry results, status and mandatory manual-review flag.
- `RECOVERY_SEARCH_EVIDENCE.csv`: search result title/snippet/URL/query with `unverified_search_candidate` status.
- `RECOVERY_REPORT.json`: aggregate counts and guardrails only.

Possible statuses: `website_retry_found`, `directory_candidates_found`, `still_unresolved`. A recovered website email/phone remains a candidate until its evidence URL is reviewed. A search-result snippet is never promoted automatically to a contact field.

## Run

Open Actions in the `recovery-pass-17-sites` branch and run **Recover unresolved prequalified prospects**. The job compiles the script, runs offline tests, requires the 17-row invariant, and commits all contact/search evidence only to the private operations repository. A seven-day artifact contains only the aggregate report.
