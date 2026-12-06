import unittest
from datetime import date

from api.services import compare_text, temporal_status


class TemporalStatusTests(unittest.TestCase):
    def test_unverified_text_never_claims_effective(self):
        self.assertEqual(temporal_status({"is_verified": False}, date(2026, 1, 1)), "unverified")

    def test_missing_start_date_is_unknown(self):
        self.assertEqual(temporal_status({"is_verified": True, "effective_from": None}, date(2026, 1, 1)), "unknown")

    def test_effective_window_is_inclusive(self):
        version = {"is_verified": True, "effective_from": date(2020, 1, 1), "effective_to": date(2025, 12, 31)}
        self.assertEqual(temporal_status(version, date(2025, 12, 31)), "effective")
        self.assertEqual(temporal_status(version, date(2026, 1, 1)), "expired")

    def test_future_version_is_not_yet_effective(self):
        version = {"is_verified": True, "effective_from": date(2027, 1, 1), "effective_to": None}
        self.assertEqual(temporal_status(version, date(2026, 12, 6)), "not_yet_effective")


class ComparisonTests(unittest.TestCase):
    def test_line_diff_marks_additions_and_removals(self):
        diff = compare_text("المادة الأولى\nنص قديم", "المادة الأولى\nنص جديد\nإضافة")
        self.assertIn({"change": "removed", "text": "نص قديم"}, diff)
        self.assertIn({"change": "added", "text": "نص جديد"}, diff)
        self.assertIn({"change": "added", "text": "إضافة"}, diff)


if __name__ == "__main__":
    unittest.main()
