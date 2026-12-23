# Recovery pass for unresolved 69-site prospects

This is a separate, manually dispatched second-pass action for the 17 prospects whose first-pass `contact_status` was `not_found`.

## Account and data boundaries
- Run from `hometownredesign/website-lead-hunting` under the Hometown Redesign GitHub account, on the existing `git-chatgpt` branch.
- Read first-pass data from private `hometownredesign/website-lead-hunting-operations`, branch `git-chatgpt`.
- Yahoo remains the authoritative lead-hunting source of truth; this pass does not modify the Yahoo source or its mirror.
- Results go only to `imports/website-quality-report-69-recovery/` in the private operations repository.
- Original first-pass outputs, internal scores, factor JSON, High/Medium files and master scorecards are not modified.

## Method
1. Require exactly 17 unique `not_found` rows; stop if the invariant differs.
2. Retry each official website using up to four HTTP/HTTPS and www/non-www variants through the existing public-IP, same-host redirect, page-count, response-size and timeout protections.
3. Search public DuckDuckGo HTML results for domain + location + business/contact and domain + phone/email. Store result titles, snippets and URLs as unverified candidates only.
4. Keep all results private and require manual review. No forms are submitted and no outreach is sent.

## Outputs
- `RECOVERY_QUEUE.csv`: one row per unresolved site, retry candidates/status and manual-review flag.
- `RECOVERY_SEARCH_EVIDENCE.csv`: search titles/snippets/URLs/queries marked `unverified_search_candidate`.
- `RECOVERY_REPORT.json`: aggregate counts and guardrails only.

Possible statuses: `website_retry_found`, `directory_candidates_found`, `still_unresolved`. No search snippet is promoted automatically to a verified contact fact.

## Run
Open Actions in the existing `git-chatgpt` branch and run **Recover unresolved prequalified prospects**. The action compiles the script, runs offline tests, enforces the 17-row invariant, and commits evidence only to the private operations repository. The seven-day artifact contains only the aggregate report.
