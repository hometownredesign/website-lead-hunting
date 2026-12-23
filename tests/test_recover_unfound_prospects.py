import csv
import tempfile
import unittest
from pathlib import Path
from tools.recover_unfound_prospects import not_found_rows, url_variants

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

if __name__=="__main__": unittest.main()
