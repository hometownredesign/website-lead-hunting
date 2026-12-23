# Targeted directory recovery for the remaining 14 prospects

## Scope and safeguards
- Run from `hometownredesign/website-lead-hunting`, branch `git-chatgpt`, using the Hometown Redesign GitHub account.
- Read the previous private recovery queue and enriched prospect CSV from `hometownredesign/website-lead-hunting-operations`, branch `git-chatgpt`.
- Select exactly 14 unique rows whose prior `recovery_status` is `still_unresolved`. Stop if the count or uniqueness invariant fails.
- This pass is directory-search only. It does not repeat website retries for the three rows already found.
- Search-result titles, URLs and snippets are unverified candidates. No email, phone, named person, or business identity is promoted into verified contact fields.
- Internal visual scores, factor-point JSON, High/Medium outcomes and source data remain unchanged.

## Parser repair
- Use POST requests to DuckDuckGo's no-JavaScript HTML endpoint, with the Lite endpoint as a fallback.
- Parse title anchors and snippet elements independently of their nesting depth and support both HTML and Lite class names.
- Unwrap DuckDuckGo redirect URLs, reject non-HTTP(S) destinations, and deduplicate results by destination URL.
- Regression tests include multiple results, nested snippets and redirect links. A zero-result response remains a zero-result response; it is not reported as a parser success.

## Targeted second pass
For each of the 14 sites, run three bounded domain/location/contact queries. Save all search results with their query and source URL, marked `unverified_search_candidate`. Append four `directory_*` columns to the enriched prospect CSV for the 14 targeted rows; keep the full evidence in the private directory-recovery folder.

## Outputs
- Updated `PREQUALIFIED_PROSPECTS.csv` in the original private import folder.
- `DIRECTORY_RECOVERY_QUEUE.csv`, one row per target.
- `DIRECTORY_SEARCH_EVIDENCE.csv`, individual candidate results.
- `DIRECTORY_RECOVERY_REPORT.json`, aggregate counts and guardrails.
- A seven-day Actions artifact containing only the aggregate report.

## Run
Open Actions on the existing `git-chatgpt` branch and run **Targeted directory recovery for remaining prospects**. No pull request is created.
