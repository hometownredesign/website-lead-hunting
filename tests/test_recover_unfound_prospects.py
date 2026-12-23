import unittest
from tools.recover_unfound_prospects import not_found_rows, url_variants, parse_search_html, unwrap_result_url


class RecoveryTests(unittest.TestCase):
    def test_selects_exactly_17_unique_not_found_rows(self):
        rows=[{"contact_status":"not_found","website_url":f"https://site{i}.example"} for i in range(17)]
        rows += [{"contact_status":"complete","website_url":"https://done.example"}]
        self.assertEqual(len(not_found_rows(rows)),17)

    def test_rejects_count_or_duplicate_mismatch(self):
        with self.assertRaises(ValueError):
            not_found_rows([{"contact_status":"not_found","website_url":"https://one.example"}])
        rows=[{"contact_status":"not_found","website_url":"https://same.example"} for _ in range(17)]
        with self.assertRaises(ValueError):
            not_found_rows(rows)

    def test_url_variants_stay_on_normalized_host(self):
        values=url_variants("http://www.example.com")
        self.assertTrue(values)
        self.assertTrue(all("example.com" in x for x in values))
        self.assertLessEqual(len(values),4)

    def test_parses_multiple_ddg_html_results_with_nested_snippets(self):
        html = """
        <div id="links">
          <div class="result results_links">
            <h2><a class="result__a" href="https://example.com/contact">Example Contact</a></h2>
            <div class="result__extras"><a class="result__snippet">Call us at 555-0100 <b>or email</b> info@example.com.</a></div>
          </div>
          <div class="result results_links">
            <h2><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdirectory.example%2Flisting">Directory Listing</a></h2>
            <div class="result__snippet">Local business profile and contact details.</div>
          </div>
        </div>
        """
        results = parse_search_html(html)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["title"], "Example Contact")
        self.assertIn("555-0100", results[0]["snippet"])
        self.assertEqual(results[1]["url"], "https://directory.example/listing")
        self.assertIn("Local business", results[1]["snippet"])

    def test_unwraps_ddg_redirect(self):
        self.assertEqual(
            unwrap_result_url("https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fx"),
            "https://example.com/x",
        )


if __name__=="__main__":
    unittest.main()
