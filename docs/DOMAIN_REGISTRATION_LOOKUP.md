# Domain registration and DNS context lookup

## Purpose

This read-only utility gathers public domain-registration, DNS, and IP-network registration context for domains in the private ChatGPT High/Medium shortlist. It selects rows whose `provisional_outcome` or `final_outcome` is `high`, deduplicates registrable domains, and writes a detailed lookup CSV and Markdown report. Verified registrar and DNS provider context is also merged into the `Registrar-vs-DNS` column of the canonical `scores/HIGH_MEDIUM_CANDIDATES.csv`.

It does **not** calculate or modify any lead score, qualification, ranking, contact field, or candidate identity. The only candidate CSV change is the `Registrar-vs-DNS` context column. When provider identification is unavailable, the column preserves the actual live nameserver hostnames. Partial evidence is retained with an explicit unavailable status rather than discarded. DNS setup is recorded only as infrastructure/location context.

## Data collected

- RDAP registrar name and IANA registrar identifier, where published.
- Registration, last-changed, and expiration dates.
- Domain status and registry-delegated nameservers.
- Live DNS nameservers, A/AAAA addresses, and MX records through DNS-over-HTTPS.
- A heuristic DNS-provider hint from public nameserver hostnames.
- IP-network RDAP registration name, handle, organization, and registry country for resolved addresses.
- Comparison of RDAP nameservers and live DNS nameservers.
- Lookup timestamp, source URL, and explicit unavailable/error status.

ICANN designated RDAP the definitive source for gTLD registration data from 28 January 2025. IANA bootstrap files are used to discover authoritative RDAP servers for domains and IP addresses.

## Serialized execution

The script processes domains one at a time in a single sequential loop. Within each domain it performs RDAP, DNS, and IP-network RDAP requests sequentially; the HTTP client also spaces requests and caches repeated URLs. There is no thread pool, async fan-out, per-domain matrix, or parallel batch execution. The workflow concurrency group queues additional workflow runs rather than cancelling or overlapping them.

## Interpretation limits

- A DNS provider label is a hostname-based hint, not proof of a commercial relationship.
- IP registry country and network organization describe address allocation records, not the business's physical location or owner location.
- Registrar country is extracted only when public RDAP data exposes an address; it may be blank or redacted.
- Nameserver differences and DNS query outcomes are recorded without classifying a site as good, bad, safe, unsafe, or technically poor.
- RDAP and DNS are point-in-time public observations and can change.
- The utility does not perform WHOIS scraping, port scans, website crawling, or contact-data collection.

## Run

Use **Actions → Domain registration and DNS context lookup → Run workflow** in the public repository. The `limit` input defaults to `0` (all unique High domains); a positive number limits the run for a small test.

For a focused repair or diagnostic, the optional `domain` workflow input restricts the run to one exact registrable domain. The workflow checks out the private `hometownredesign/website-lead-hunting-operations` repository on `git-chatgpt` using `PRIVATE_RESULTS_TOKEN`, reads and updates `scores/HIGH_MEDIUM_CANDIDATES.csv` on the private branch. It adds or updates `Registrar-vs-DNS` using every supported partial result: recognized DNS providers use their provider label; otherwise live DNS nameservers are recorded verbatim. If one side is unavailable, that limitation is stated in the value. Detailed lookup outputs and a snapshot of the updated canonical CSV are also saved under:

- `domain-registration-lookups/run-<workflow-run-id>/`
- `domain-registration-lookups/latest/`

No business-level result CSV or report is uploaded as an artifact to the public repository. The public Actions summary contains only non-sensitive run notes.

## Local tests

```bash
python -m pip install tldextract==5.3.0
python -m py_compile tools/domain_registration_lookup.py
python -m unittest tests.test_domain_registration_lookup -v
```
