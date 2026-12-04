import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import json
import unittest

from budget import (
    WINDOW_NEW,
    WINDOW_OLD,
    compare,
    destinations,
    kept_entries,
    writes_per_insert,
)


class BudgetTest(unittest.TestCase):
    def test_one_table_has_four_writes(self):
        self.assertEqual(writes_per_insert(1, 0, False), 4)

    def test_views_multiply_only_when_dedup_is_on(self):
        self.assertEqual(destinations(1, 6, False), 1)
        self.assertEqual(destinations(1, 6, True), 7)

    def test_six_views_is_seven_times_the_cost(self):
        off = writes_per_insert(1, 6, False)
        on = writes_per_insert(1, 6, True)
        self.assertEqual(on, off * 7)

    def test_window_change_is_ten_times(self):
        self.assertEqual(WINDOW_NEW, 10 * WINDOW_OLD)
        self.assertEqual(kept_entries(1, 0, False, WINDOW_NEW), 10 * kept_entries(1, 0, False, WINDOW_OLD))

    def test_views_off_keeps_no_view_entries(self):
        self.assertEqual(kept_entries(1, 6, False, WINDOW_NEW), WINDOW_NEW)
        self.assertEqual(kept_entries(1, 6, True, WINDOW_NEW), 7 * WINDOW_NEW)

    def test_the_published_shape(self):
        # One insert, six chained views: 1 destination becomes 7, and the
        # window grows tenfold. That is the 70x the incident reported.
        case = {"name": "six_views", "tables": 1, "views": 6, "inserts_per_second": 264}
        result = compare(case)
        self.assertEqual(result["before"]["writes_per_insert"], 4)
        self.assertEqual(result["after"]["writes_per_insert"], 28)
        self.assertEqual(result["ratio"]["writes_per_insert"], 7)
        self.assertEqual(result["ratio"]["kept_entries"], 70)

    def test_three_nodes_scale_the_rate_not_the_entry_count(self):
        one = compare({"name": "a", "tables": 1, "views": 6, "inserts_per_second": 264})
        three = compare({"name": "b", "tables": 1, "views": 6, "inserts_per_second": 792})
        self.assertEqual(three["after"]["writes_per_second"], 3 * one["after"]["writes_per_second"])
        self.assertEqual(three["after"]["kept_entries"], one["after"]["kept_entries"])

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            destinations(0, 0, False)
        with self.assertRaises(ValueError):
            kept_entries(1, 0, False, -1)

    def test_fixture_matches_the_source(self):
        spec = json.loads(Path("fixtures/cases.json").read_text())
        self.assertEqual(spec["window_old"], WINDOW_OLD)
        self.assertEqual(spec["window_new"], WINDOW_NEW)
        self.assertEqual(spec["dedup_insert_since"], "26.2")
        self.assertEqual(spec["mv_dedup_since"], "26.2")


if __name__ == "__main__":
    unittest.main()
