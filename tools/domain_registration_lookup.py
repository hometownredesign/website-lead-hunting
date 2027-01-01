#!/usr/bin/env python3
"""Read-only RDAP, DNS, and IP-network context lookup. Never changes candidate scores or source data."""
from __future__ import annotations
import argparse, csv, ipaddress, json, time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen
import tldextract

USER_AGENT = "HometownRedesign-DomainContextLookup/1.0 (+https://hometownredesign.com)"
BOOTSTRAPS = {
    "dns": "https://data.iana.org/rdap/dns.json",
    "ipv4": "https://data.iana.org/rdap/ipv4.json",
    "ipv6": "https://data.iana.org/rdap/ipv6.json",
}
DOH = "https://cloudflare-dns.com/dns-query"
EXTRACT = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)

PROVIDERS = (
    ("Cloudflare", ("cloudflare.com", "cloudflare.net")),
    ("Amazon Route 53", ("awsdns-", "awsdns.")),
    ("Google Cloud DNS", ("googledomains.com",)),
    ("Microsoft Azure DNS", ("azure-dns.",)),
    ("GoDaddy", ("domaincontrol.com",)),
    ("Namecheap", ("registrar-servers.com", "namecheaphosting.com")),
    ("Squarespace", ("squarespacedns.com",)),
    ("Wix", ("wixdns.net",)),
    ("DNS Made Easy", ("dnsmadeeasy.com",)),
    ("NS1", ("nsone.net",)),
    ("DigitalOcean", ("digitalocean.com",)),
    ("Akamai / Linode", ("linode.com", "akam.net")),
    ("Hetzner", ("hetzner.com",)),
    ("OVH", ("ovh.net", "ovh.ca")),
    ("Bluehost", ("bluehost.com",)),
    ("HostGator", ("hostgator.com",)),
    ("DreamHost", ("dreamhost.com",)),
    ("Network Solutions", ("worldnic.com",)),
)

class LookupErrorDetail(Exception):
    pass

class HttpClient:
    def __init__(self, interval=0.25):
        self.interval, self.last_request, self.cache = interval, 0.0, {}

    def get_json(self, url, accept="application/rdap+json, application/dns-json, application/json"):
        if url in self.cache:
            return self.cache[url]
        last_error = "request_failed"
        for attempt in range(3):
            pause = self.interval - (time.monotonic() - self.last_request)
            if pause > 0:
                time.sleep(pause)
            req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
            try:
                with urlopen(req, timeout=20) as response:
                    self.last_request = time.monotonic()
                    value = json.loads(response.read().decode("utf-8"))
                    self.cache[url] = value
                    return value
            except HTTPError as exc:
                self.last_request = time.monotonic()
                if exc.code == 404:
                    raise LookupErrorDetail("not_found") from exc
                last_error = f"HTTP {exc.code}"
                if exc.code not in (408, 425, 429, 500, 502, 503, 504):
                    break
                retry = exc.headers.get("Retry-After", "")
                time.sleep(min(float(retry), 30) if retry.isdigit() else 2 ** attempt)
            except (URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
                self.last_request = time.monotonic()
                last_error = f"{type(exc).__name__}: {exc}"
                time.sleep(2 ** attempt)
        raise LookupErrorDetail(last_error)

def normalize_host(value):
    raw = (value or "").strip()
    if not raw:
        return ""
    parsed = urlsplit(raw if "://" in raw else "https://" + raw)
    host = (parsed.hostname or "").strip(".").lower()
    if host.startswith("www."):
        host = host[4:]
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return ""

def registrable_domain(host):
    if not host:
        return ""
    parts = EXTRACT(host)
    return f"{parts.domain}.{parts.suffix}".lower() if parts.domain and parts.suffix else ""

def vcard(entity):
    out = {}
    card = entity.get("vcardArray")
    if not isinstance(card, list) or len(card) < 2:
        return out
    for item in card[1]:
        if isinstance(item, list) and len(item) >= 4 and item[0] in ("fn", "org", "adr"):
            value = item[3]
            if isinstance(value, list):
                value = ", ".join(str(x) for x in value if x)
            out[item[0]] = str(value)
    return out

def registrar_details(entities):
    for entity in entities or []:
        if "registrar" not in entity.get("roles", []):
            continue
        card = vcard(entity)
        registrar = card.get("org") or card.get("fn") or entity.get("handle", "")
        iana_id = next((str(p.get("identifier", "")) for p in entity.get("publicIds", [])
                        if "iana registrar" in str(p.get("type", "")).lower()), "")
        address = card.get("adr", "")
        return registrar, iana_id, address.split(",")[-1].strip() if address else ""
    return "", "", ""

def rdap_events(events):
    accepted = {"registration", "last changed", "expiration"}
    return {str(e.get("eventAction", "")).lower(): e.get("eventDate", "")
            for e in events or [] if str(e.get("eventAction", "")).lower() in accepted}

def rdap_domain(domain, client, bootstrap):
    matches = []
    for service in bootstrap.get("services", []):
        if not isinstance(service, list) or len(service) != 2:
            continue
        suffixes, urls = service
        for suffix in suffixes:
            suffix = str(suffix).lower().lstrip(".")
            if domain == suffix or domain.endswith("." + suffix):
                matches.append((len(suffix), urls))
    if not matches:
        return {"status": "unsupported", "error": "No IANA RDAP service for suffix", "source_url": ""}
    urls = max(matches, key=lambda item: item[0])[1]
    if not urls:
        return {"status": "unsupported", "error": "No RDAP URL in IANA bootstrap", "source_url": ""}
    url = f"{str(urls[0]).rstrip('/')}/domain/{quote(domain, safe='.-')}"
    try:
        data = client.get_json(url)
    except LookupErrorDetail as exc:
        return {"status": "not_found" if str(exc) == "not_found" else "error",
                "error": str(exc), "source_url": url}
    registrar, registrar_id, registrar_country = registrar_details(data.get("entities", []))
    events = rdap_events(data.get("events", []))
    nameservers = sorted({str(n.get("ldhName", "")).rstrip(".").lower()
                          for n in data.get("nameservers", []) or [] if n.get("ldhName")})
    return {
        "status": "found", "error": "", "source_url": url,
        "rdap_name": data.get("ldhName") or data.get("unicodeName") or domain,
        "registrar": registrar, "registrar_iana_id": registrar_id,
        "registrar_country": registrar_country,
        "created_at": events.get("registration", ""),
        "updated_at": events.get("last changed", ""),
        "expires_at": events.get("expiration", ""),
        "domain_status": "; ".join(data.get("status", []) or []),
        "registered_nameservers": nameservers,
    }

def doh(name, record_type, client):
    url = DOH + "?" + urlencode({"name": name, "type": record_type})
    try:
        data = client.get_json(url, accept="application/dns-json")
    except LookupErrorDetail as exc:
        return [], str(exc)
    status = int(data.get("Status", -1))
    if status:
        return [], f"DNS status {status}"
    values = []
    for answer in data.get("Answer", []) or []:
        value = str(answer.get("data", "")).strip()
        if record_type == "NS":
            value = value.rstrip(".").lower()
        elif record_type == "MX":
            bits = value.split()
            if len(bits) == 2:
                value = f"{bits[0]} {bits[1].rstrip('.').lower()}"
        if value:
            values.append(value)
    return sorted(set(values)), ""

def provider_hint(nameservers):
    joined = " ".join(nameservers).lower()
    for provider, hints in PROVIDERS:
        if any(hint in joined for hint in hints):
            return provider
    return "Unidentified / custom"


def registrar_dns_value(result):
    """Preserve partial evidence; use live nameservers when provider is unknown."""
    rdap_status = (result.get("rdap_status") or "").strip()
    dns_status = (result.get("dns_lookup_status") or "").strip()
    registrar = (result.get("registrar") or "").strip() if rdap_status == "found" else ""
    if not registrar:
        registrar = f"unavailable ({rdap_status or 'not returned'})"

    hint = (result.get("dns_provider_hint") or "").strip()
    live_ns = (result.get("live_dns_nameservers") or "").strip()
    registered_ns = (result.get("registered_nameservers") or "").strip()
    if hint and hint != "Unidentified / custom":
        dns = hint
    elif live_ns:
        dns = live_ns
    elif dns_status == "resolved" and registered_ns:
        dns = registered_ns
    else:
        dns = f"unavailable ({dns_status or 'not returned'})"
    return f"Registrar: {registrar}, DNS: {dns}"

def rdap_ip(ip, client, bootstraps):
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return {"ip": ip, "status": "invalid"}
    bootstrap = bootstraps["ipv4" if address.version == 4 else "ipv6"]
    candidates = []
    for service in bootstrap.get("services", []) or []:
        if not isinstance(service, list) or len(service) != 2:
            continue
        prefixes, urls = service
        for prefix in prefixes:
            try:
                network = ipaddress.ip_network(prefix, strict=False)
                if address in network:
                    candidates.append((network.prefixlen, urls))
            except ValueError:
                pass
    if not candidates:
        return {"ip": ip, "status": "unsupported"}
    urls = max(candidates, key=lambda item: item[0])[1]
    if not urls:
        return {"ip": ip, "status": "unsupported"}
    url = f"{str(urls[0]).rstrip('/')}/ip/{quote(ip, safe=':')}"
    try:
        data = client.get_json(url)
    except LookupErrorDetail as exc:
        return {"ip": ip, "status": "error", "error": str(exc)}
    orgs = []
    for entity in data.get("entities", []) or []:
        card = vcard(entity)
        org = card.get("org") or card.get("fn")
        if org and org not in orgs:
            orgs.append(org)
    return {"ip": ip, "status": "found", "network_name": data.get("name", ""),
            "network_handle": data.get("handle", ""), "registry_country": data.get("country", ""),
            "network_organizations": orgs, "source_url": url}

def read_high_domains(path):
    grouped = defaultdict(lambda: {"business_names": set(), "listed_locations": set(), "candidate_count": 0})
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"website_url", "business_name", "location"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError("Candidate CSV missing columns: " + ", ".join(sorted(missing)))
        for row in reader:
            outcomes = {
                (row.get("provisional_outcome") or "").strip().lower(),
                (row.get("final_outcome") or "").strip().lower(),
            }
            if "high" not in outcomes:
                continue
            domain = registrable_domain(normalize_host(row.get("website_url", "")))
            if not domain:
                continue
            grouped[domain]["candidate_count"] += 1
            if row.get("business_name"):
                grouped[domain]["business_names"].add(row["business_name"].strip())
            if row.get("location"):
                grouped[domain]["listed_locations"].add(row["location"].strip())
    return [{"domain": d, "business_names": " | ".join(sorted(v["business_names"])),
             "listed_locations": " | ".join(sorted(v["listed_locations"])),
             "candidate_count": v["candidate_count"]} for d, v in sorted(grouped.items())]

def lookup_one(record, client, bootstraps, ip_cache):
    domain = record["domain"]
    rdap = rdap_domain(domain, client, bootstraps["dns"])
    ns, ns_err = doh(domain, "NS", client)
    a, a_err = doh(domain, "A", client)
    aaaa, aaaa_err = doh(domain, "AAAA", client)
    mx, mx_err = doh(domain, "MX", client)
    ips = sorted(set(a + aaaa))
    ip_info = []
    for ip in ips:
        if ip not in ip_cache:
            ip_cache[ip] = rdap_ip(ip, client, bootstraps)
        ip_info.append(ip_cache[ip])
    registered = rdap.get("registered_nameservers", [])
    comparison = ""
    if rdap.get("status") == "found":
        comparison = "match" if set(registered) == set(ns) else "different_or_incomplete"
    errors = [x for x in (rdap.get("error"), ns_err, a_err, aaaa_err, mx_err) if x]
    dns_status = "resolved" if (ns or a or aaaa or mx) else ("query_error" if errors else "no_records")
    return {
        **record, "rdap_status": rdap.get("status", ""), "rdap_name": rdap.get("rdap_name", ""),
        "registrar": rdap.get("registrar", ""), "registrar_iana_id": rdap.get("registrar_iana_id", ""),
        "registrar_country": rdap.get("registrar_country", ""),
        "created_at": rdap.get("created_at", ""), "updated_at": rdap.get("updated_at", ""),
        "expires_at": rdap.get("expires_at", ""), "domain_status": rdap.get("domain_status", ""),
        "registered_nameservers": "; ".join(registered), "live_dns_nameservers": "; ".join(ns),
        "nameserver_comparison": comparison, "dns_provider_hint": provider_hint(ns or registered),
        "dns_lookup_status": dns_status, "a_records": "; ".join(a), "aaaa_records": "; ".join(aaaa),
        "mx_records": "; ".join(mx), "ip_network_context_json": json.dumps(ip_info, sort_keys=True),
        "rdap_source_url": rdap.get("source_url", ""),
        "lookup_timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "lookup_notes": "; ".join(errors),
    }

COLUMNS = [
    "domain", "business_names", "listed_locations", "candidate_count", "rdap_status", "rdap_name",
    "registrar", "registrar_iana_id", "registrar_country", "created_at", "updated_at", "expires_at",
    "domain_status", "registered_nameservers", "live_dns_nameservers", "nameserver_comparison",
    "dns_provider_hint", "dns_lookup_status", "a_records", "aaaa_records", "mx_records",
    "ip_network_context_json", "rdap_source_url", "lookup_timestamp_utc", "lookup_notes",
]

def write_outputs(rows, outdir):
    outdir.mkdir(parents=True, exist_ok=True)
    csv_path, report_path = outdir / "DOMAIN_REGISTRATION_LOOKUP.csv", outdir / "DOMAIN_REGISTRATION_REPORT.md"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    rdap_counts, providers = defaultdict(int), defaultdict(int)
    for row in rows:
        rdap_counts[row.get("rdap_status", "unknown")] += 1
        providers[row.get("dns_provider_hint", "unknown")] += 1
    lines = [
        "# Domain registration and DNS context lookup", "",
        f"- Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"- Unique domains: {len(rows)}",
        "- RDAP outcomes: " + (", ".join(f"{k}={v}" for k, v in sorted(rdap_counts.items())) or "none"),
        "- DNS provider hints: " + (", ".join(f"{k}={v}" for k, v in sorted(providers.items())) or "none"),
        "", "## Interpretation and limits", "",
        "- Informational infrastructure and location context only; no scoring or classification impact.",
        "- DNS provider labels are hostname-based hints, not verified commercial relationships.",
        "- IP registry country and network organization describe address allocation, not the business's physical location.",
        "- Registrar location may be absent, privacy-redacted, or incomplete in public RDAP data.",
        "- Nameserver differences are recorded as context only, not a quality finding.",
        "- RDAP and DNS observations are point-in-time and may change.", "",
        "## Per-domain results", "",
        "| Domain | Business | Listed location | Registrar | DNS provider hint | RDAP | DNS |",
        "|---|---|---|---|---|---|---|",
    ]
    def cell(value):
        return str(value or "").replace("|", "\\|").replace("\n", " ")
    for row in rows:
        lines.append("| " + " | ".join(cell(row.get(k, "")) for k in
                     ("domain", "business_names", "listed_locations", "registrar",
                      "dns_provider_hint", "rdap_status", "dns_lookup_status")) + " |")
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return csv_path, report_path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--outdir", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=0, help="0 means all unique High domains")
    parser.add_argument("--domain", default="", help="Optional exact registrable domain to look up")
    args = parser.parse_args()
    records = read_high_domains(args.input)
    if args.domain:
        target = registrable_domain(normalize_host(args.domain))
        records = [record for record in records if record["domain"] == target]
        if not records:
            raise SystemExit(f"Requested domain is not present in the High shortlist: {target or args.domain}")
    if args.limit > 0:
        records = records[:args.limit]
    print(f"Selected {len(records)} unique domains from High provisional outcomes.")
    client, bootstraps = HttpClient(), {}
    for key, url in BOOTSTRAPS.items():
        try:
            bootstraps[key] = client.get_json(url)
        except LookupErrorDetail as exc:
            raise SystemExit(f"Could not load IANA {key} RDAP bootstrap: {exc}")
    ip_cache, rows = {}, []
    # Intentionally serial: finish every RDAP/DNS/IP request for one domain
    # before starting the next. Do not replace this loop with threads, asyncio,
    # a process pool, or a matrix job; predictable provider request rates matter.
    for index, record in enumerate(records, 1):
        print(f"[{index}/{len(records)}] {record['domain']}", flush=True)
        try:
            rows.append(lookup_one(record, client, bootstraps, ip_cache))
        except Exception as exc:
            rows.append({**record, "rdap_status": "error", "dns_provider_hint": "Unknown",
                         "dns_lookup_status": "query_error",
                         "lookup_timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         "lookup_notes": f"{type(exc).__name__}: {exc}"})
    csv_path, report_path = write_outputs(rows, args.outdir)
    print(json.dumps({"domains_processed": len(rows), "csv": str(csv_path), "report": str(report_path)}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
