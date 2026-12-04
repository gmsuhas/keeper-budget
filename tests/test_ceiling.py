import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import unittest

from agent import propose
from ceiling import added_ensembles, breakeven, headroom, split


def _w(name, rate):
    return {"name": name, "writes_per_second": rate}


class CeilingTest(unittest.TestCase):
    def test_breakeven_for_the_six_view_insert(self):
        # 28 Keeper writes per insert, 5,000 writes per second available.
        self.assertEqual(breakeven(28, 5000), 178)

    def test_breakeven_shrinks_as_dedup_multiplies_cost(self):
        plain = breakeven(4, 5000)
        fanned = breakeven(28, 5000)
        self.assertGreater(plain, fanned)
        self.assertEqual(plain, 1250)

    def test_headroom_flags_the_overrun(self):
        under = headroom([_w("a", 1000)], 5000)
        self.assertFalse(under["over"])
        self.assertEqual(under["free"], 4000)
        over = headroom([_w("a", 4200), _w("b", 3000)], 5000)
        self.assertTrue(over["over"])
        self.assertEqual(over["used"], 7200)

    def test_one_ensemble_holds_what_fits(self):
        placed = split([_w("a", 2000), _w("b", 2000)], [5000])
        self.assertEqual(placed["overflow"], [])
        self.assertEqual(sorted(placed["ensembles"][0]["names"]), ["a", "b"])

    def test_largest_workload_is_placed_first(self):
        # big is seen first even though it is listed second, and small still
        # fits beside it, so the second ensemble stays empty.
        placed = split([_w("small", 1000), _w("big", 4000)], [5000, 5000])
        self.assertEqual(placed["ensembles"][0]["names"], ["big", "small"])
        self.assertEqual(placed["ensembles"][1]["names"], [])

    def test_a_second_ensemble_absorbs_the_overflow(self):
        workloads = [_w("replication", 4200), _w("s3queue", 3000)]
        self.assertEqual(split(workloads, [5000])["overflow"], ["s3queue"])
        self.assertEqual(added_ensembles(workloads, 5000), 1)
        placed = split(workloads, [5000, 5000])
        self.assertEqual(placed["overflow"], [])
        self.assertEqual(placed["ensembles"][1]["names"], ["s3queue"])

    def test_a_workload_wider_than_one_ensemble_cannot_be_split(self):
        with self.assertRaises(ValueError):
            added_ensembles([_w("too_big", 9000)], 5000)

    def test_agent_keeps_a_cluster_that_fits(self):
        plan = propose([_w("replication", 4200)], 5000)
        self.assertEqual(plan["action"], "keep")
        self.assertEqual(plan["ensembles"], 1)

    def test_agent_asks_for_a_second_ensemble(self):
        plan = propose([_w("replication", 4200), _w("s3queue", 3000), _w("kafka", 1600)], 5000)
        self.assertEqual(plan["action"], "split")
        self.assertEqual(plan["ensembles"], 2)
        self.assertEqual(plan["overflow"], [])

    def test_agent_refuses_what_no_ensemble_can_hold(self):
        plan = propose([_w("huge", 9000)], 5000)
        self.assertEqual(plan["action"], "unplaceable")
        self.assertEqual(plan["overflow"], ["huge"])

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            breakeven(0, 5000)
        with self.assertRaises(ValueError):
            headroom([_w("a", 1)], 0)
        with self.assertRaises(ValueError):
            split([_w("a", 1)], [])


if __name__ == "__main__":
    unittest.main()
