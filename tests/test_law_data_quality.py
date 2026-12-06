import unittest
from dataclasses import dataclass, field

from law_data_quality import content_hash, deduplicate_records, validate_record


@dataclass
class Record:
    law_number: str
    year: int
    title: str
    source_url: str = "https://example.org/source"
    raw_text: str = ""
    quality_passed: bool = True
    articles: list = field(default_factory=list)


class QualityTests(unittest.TestCase):
    def test_deduplicate_selects_more_complete_duplicate_stably(self):
        sparse = Record("12", 2020, "Law")
        rich = Record("12", 2020, "Law", raw_text="text", articles=[{"article_number": "1"}])
        self.assertEqual(deduplicate_records([sparse, rich]), [rich])

    def test_unkeyed_rows_are_retained(self):
        row = Record("", 2020, "unknown")
        self.assertEqual(deduplicate_records([row]), [row])

    def test_validation_reports_missing_source_key(self):
        self.assertIn("missing_law_number", validate_record({"title": "Law", "year": 2020}))

    def test_exact_content_hash_is_deterministic(self):
        self.assertEqual(content_hash("نص قانوني"), content_hash("نص قانوني"))
        self.assertNotEqual(content_hash("نص"), content_hash("نص "))


if __name__ == "__main__":
    unittest.main()
