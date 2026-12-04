import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import json
import unittest

from budget import WINDOW_NEW, WINDOW_OLD, compare, destinations, kept_entries


class BudgetTest(unittest.TestCase):
    def test_views_multiply_only_when_dedup_is_on(self):
        self.assertEqual(destinations(1, 6, False), 1)
        self.assertEqual(destinations(1, 6, True), 7)

    def test_window_change_is_ten_times(self):
        self.assertEqual(WINDOW_NEW, 10 * WINDOW_OLD)
        self.assertEqual(kept_entries(1, 0, False, WINDOW_NEW), 10 * kept_entries(1, 0, False, WINDOW_OLD))

    def test_views_off_keeps_no_view_entries(self):
        self.assertEqual(kept_entries(1, 6, False, WINDOW_NEW), WINDOW_NEW)
        self.assertEqual(kept_entries(1, 6, True, WINDOW_NEW), 7 * WINDOW_NEW)

    def test_partitions_multiply_the_window(self):
        # The cleanup thread counts the window per partition, so a table
        # written across 30 partitions holds 30 windows at once.
        one = kept_entries(1, 0, False, WINDOW_NEW, partitions=1)
        thirty = kept_entries(1, 0, False, WINDOW_NEW, partitions=30)
        self.assertEqual(thirty, 30 * one)
        self.assertEqual(thirty, 300_000)

    def test_the_published_shape(self):
        # One table, six chained views, one partition: 1 destination becomes
        # 7 and the window grows tenfold. 70x entries, which is the incident.
        case = {"name": "six_views", "tables": 1, "views": 6}
        result = compare(case)
        self.assertEqual(result["before"]["kept_entries"], 1_000)
        self.assertEqual(result["after"]["kept_entries"], 70_000)
        self.assertEqual(result["kept_ratio"], 70)

    def test_partitions_apply_to_both_sides(self):
        case = {"name": "daily", "tables": 1, "views": 6, "partitions": 30}
        result = compare(case)
        self.assertEqual(result["after"]["kept_entries"], 70_000 * 30)
        self.assertEqual(result["kept_ratio"], 70)

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            destinations(0, 0, False)
        with self.assertRaises(ValueError):
            kept_entries(1, 0, False, -1)
        with self.assertRaises(ValueError):
            kept_entries(1, 0, False, 1000, partitions=0)

    def test_fixture_matches_the_source(self):
        spec = json.loads(Path("fixtures/cases.json").read_text())
        self.assertEqual(spec["window_old"], WINDOW_OLD)
        self.assertEqual(spec["window_new"], WINDOW_NEW)
        self.assertEqual(spec["dedup_insert_since"], "26.2")
        self.assertEqual(spec["mv_dedup_since"], "26.2")


if __name__ == "__main__":
    unittest.main()
