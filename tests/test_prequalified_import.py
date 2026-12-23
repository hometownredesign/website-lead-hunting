import csv
import tempfile
import unittest
from pathlib import Path
from tools.import_prequalified_prospects import run

class PrequalifiedImportTests(unittest.TestCase):
    def source(self, path, count=69):
        fields=["index","lead_website","lead_city","scan_id","scan_site_score","technical_problem_score","scan_created_at"]
        with path.open("w",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
            for i in range(count):
                w.writerow({"index":i,"lead_website":f"https://example{i}.com","lead_city":"Fishers, IN",
                    "scan_id":i+1,"scan_site_score":28,"technical_problem_score":76,"scan_created_at":"2026-04-28"})
    def test_import_keeps_external_score_separate_and_does_not_fabricate_visual_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"source.csv";self.source(src)
            report=run(src,root/"out",False)
            with (root/"out/PREQUALIFIED_PROSPECTS.csv").open(encoding="utf-8-sig",newline="") as f: rows=list(csv.DictReader(f))
            self.assertEqual(report["imported_rows"],69)
            self.assertEqual(rows[0]["external_technical_problem_score"],"76")
            self.assertEqual(rows[0]["internal_visual_assessment_status"],"not_assessed")
            self.assertEqual(rows[0]["score"],"")
            self.assertEqual(rows[0]["average_factor_points_json"],"")
            self.assertEqual(rows[0]["provisional_outcome"],"")
            self.assertFalse(report["high_medium_csv_modified"])
    def test_rejects_wrong_row_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"source.csv";self.source(src,68)
            with self.assertRaises(ValueError):run(src,root/"out",False)

if __name__=="__main__":unittest.main()
