import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import json
import unittest

from budget import WINDOW_NEW, WINDOW_OLD, compare, destinations, kept_entries, peak_entries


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

    def test_partitions_do_not_multiply_the_window(self):
        # The cleanup thread lists one directory and keeps the newest `window`
        # entries, so the cap is flat. The signature takes no partition count.
        self.assertEqual(kept_entries(1, 0, False, WINDOW_NEW), WINDOW_NEW)

    def test_the_published_shape(self):
        # One table, six chained views, one partition: 1 destination becomes
        # 7 and the window grows tenfold. 70x entries, which is the incident.
        case = {"name": "six_views", "tables": 1, "views": 6}
        result = compare(case)
        self.assertEqual(result["before"]["kept_entries"], 1_000)
        self.assertEqual(result["after"]["kept_entries"], 70_000)
        self.assertEqual(result["kept_ratio"], 70)

    def test_a_burst_overruns_the_window_until_cleanup(self):
        self.assertEqual(peak_entries(1, 0, True, 1000, 400), 1000)
        self.assertEqual(peak_entries(1, 6, True, 20, 5), 7 * 20)

    def test_the_recorded_run_matches_the_model(self):
        # results/measured.json is written by measure/run.py. If a re-run
        # disagrees with the model, this fails instead of the README quietly
        # citing a stale number.
        measured = json.loads(Path("results/measured.json").read_text())
        for case in measured["cases"]:
            views = case["views"]
            self.assertEqual(case["entries_before_cleanup"], peak_entries(1, views, True, case["window"], case["inserted"]))
            self.assertEqual(case["entries_after_cleanup"], kept_entries(1, views, True, case["window"]))
            self.assertTrue(case["capped_after_cleanup"])

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            destinations(0, 0, False)
        with self.assertRaises(ValueError):
            kept_entries(1, 0, False, -1)
        with self.assertRaises(ValueError):
            peak_entries(1, 0, True, 10, -1)

    def test_fixture_matches_the_source(self):
        spec = json.loads(Path("fixtures/cases.json").read_text())
        self.assertEqual(spec["window_old"], WINDOW_OLD)
        self.assertEqual(spec["window_new"], WINDOW_NEW)
        self.assertEqual(spec["dedup_insert_since"], "26.2")
        self.assertEqual(spec["mv_dedup_since"], "26.2")


if __name__ == "__main__":
    unittest.main()
