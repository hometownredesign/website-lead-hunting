import csv
import tempfile
import unittest
from pathlib import Path
from tools.domain_registration_lookup import normalize_host, registrable_domain, provider_hint, registrar_details, rdap_events, read_high_domains, write_outputs, registrar_dns_value

class DomainRegistrationLookupTests(unittest.TestCase):
    def test_normalize_host_and_idn(self):
        self.assertEqual(normalize_host("https://WWW.Example.com/path"), "example.com")
        self.assertEqual(normalize_host("münich.example"), "xn--mnich-kva.example")
    def test_registrable_domain_handles_multilabel_suffix(self):
        self.assertEqual(registrable_domain("www.example.co.uk"), "example.co.uk")
        self.assertEqual(registrable_domain("example.com"), "example.com")
    def test_provider_hint_is_only_a_hostname_hint(self):
        self.assertEqual(provider_hint(["ada.ns.cloudflare.com"]), "Cloudflare")
        self.assertEqual(provider_hint(["ns1.unknown.invalid"]), "Unidentified / custom")
    def test_unknown_dns_provider_preserves_live_nameservers(self):
        value = registrar_dns_value({
            "rdap_status": "found", "registrar": "Example Registrar",
            "dns_lookup_status": "resolved", "dns_provider_hint": "Unidentified / custom",
            "live_dns_nameservers": "ns1.custom-host.net; ns2.custom-host.net",
        })
        self.assertEqual(value, "Registrar: Example Registrar, DNS: ns1.custom-host.net; ns2.custom-host.net")

    def test_partial_results_are_preserved(self):
        value = registrar_dns_value({
            "rdap_status": "unsupported", "registrar": "",
            "dns_lookup_status": "resolved", "dns_provider_hint": "GoDaddy",
            "live_dns_nameservers": "ns31.domaincontrol.com; ns32.domaincontrol.com",
        })
        self.assertEqual(value, "Registrar: unavailable (unsupported), DNS: GoDaddy")
        value = registrar_dns_value({
            "rdap_status": "found", "registrar": "Example Registrar",
            "dns_lookup_status": "query_error", "dns_provider_hint": "Unidentified / custom",
        })
        self.assertEqual(value, "Registrar: Example Registrar, DNS: unavailable (query_error)")

    def test_registrar_and_events(self):
        entity = {"roles":["registrar"],"vcardArray":["vcard",[["org",{},"text","Example Registrar"]]],"publicIds":[{"type":"IANA Registrar ID","identifier":"1234"}]}
        self.assertEqual(registrar_details([entity])[:2], ("Example Registrar","1234"))
        events = rdap_events([{"eventAction":"registration","eventDate":"2020-01-01T00:00:00Z"},{"eventAction":"expiration","eventDate":"2030-01-01T00:00:00Z"}])
        self.assertEqual(events["registration"], "2020-01-01T00:00:00Z")
        self.assertEqual(events["expiration"], "2030-01-01T00:00:00Z")
    def test_only_high_rows_and_deduplicates_domains(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"candidates.csv"
            source.write_text("website_url,business_name,location,provisional_outcome,final_outcome\nhttps://www.example.com,Example One,Marquette Michigan,high,high\nhttp://example.com,Example One,Marquette Michigan,high,high\nhttps://medium.example.net,Medium Co,Somewhere,medium,medium\nhttps://manual.example.org,Manual High,Marquette Michigan,,high\n",encoding="utf-8")
            rows=read_high_domains(source)
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[0]["domain"],"example.com")
            self.assertEqual(rows[0]["candidate_count"],2)
            self.assertEqual(rows[0]["business_names"],"Example One")
            self.assertEqual(rows[1]["domain"],"manual.example.org")
    def test_outputs_do_not_contain_scoring_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows=[{"domain":"example.com","business_names":"Example","listed_locations":"Marquette, Michigan","candidate_count":1,"rdap_status":"found","dns_provider_hint":"Cloudflare","dns_lookup_status":"resolved"}]
            csv_path,report_path=write_outputs(rows,Path(tmp))
            with csv_path.open(encoding="utf-8",newline="") as handle:
                result=next(csv.DictReader(handle))
            self.assertEqual(result["domain"],"example.com")
            self.assertNotIn("score",result)
            report=report_path.read_text(encoding="utf-8")
            self.assertIn("no scoring or classification impact",report)
            self.assertIn("not the business's physical location",report)

if __name__ == "__main__":
    unittest.main()
