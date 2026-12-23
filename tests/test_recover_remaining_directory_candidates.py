import unittest
from tools.recover_remaining_directory_candidates import select_remaining


class RemainingDirectoryRecoveryTests(unittest.TestCase):
    def test_selects_exactly_14_unresolved_rows(self):
        rows = [{"recovery_status": "still_unresolved", "website_url": f"https://site{i}.example"} for i in range(14)]
        rows += [{"recovery_status": "website_retry_found", "website_url": "https://found.example"}]
        self.assertEqual(len(select_remaining(rows)), 14)

    def test_rejects_wrong_count_and_duplicate_domains(self):
        with self.assertRaises(ValueError):
            select_remaining([{"recovery_status": "still_unresolved", "website_url": "https://one.example"}])
        rows = [{"recovery_status": "still_unresolved", "website_url": "https://same.example"} for _ in range(14)]
        with self.assertRaises(ValueError):
            select_remaining(rows)


if __name__ == "__main__":
    unittest.main()
