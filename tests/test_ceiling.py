import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import unittest

from agent import propose
from ceiling import ensembles_needed, pressure, split_entries


def _w(name, entries):
    return {"name": name, "kept_entries": entries}


class CeilingTest(unittest.TestCase):
    def test_pressure_flags_the_overrun(self):
        under = pressure([_w("a", 70_000)], 500_000)
        self.assertFalse(under["over"])
        over = pressure([_w("a", 420_000), _w("b", 300_000)], 500_000)
        self.assertTrue(over["over"])
        self.assertEqual(over["held"], 720_000)

    def test_one_ensemble_holds_what_fits(self):
        placed = split_entries([_w("a", 200_000), _w("b", 200_000)], [500_000])
        self.assertEqual(placed["overflow"], [])
        self.assertEqual(sorted(placed["ensembles"][0]["names"]), ["a", "b"])

    def test_largest_workload_is_placed_first(self):
        placed = split_entries([_w("small", 100_000), _w("big", 400_000)], [500_000, 500_000])
        self.assertEqual(placed["ensembles"][0]["names"], ["big", "small"])
        self.assertEqual(placed["ensembles"][1]["names"], [])

    def test_a_second_ensemble_absorbs_the_overflow(self):
        workloads = [_w("replication", 420_000), _w("s3queue", 300_000)]
        self.assertEqual(split_entries(workloads, [500_000])["overflow"], ["s3queue"])
        self.assertEqual(ensembles_needed(workloads, 500_000), 2)
        placed = split_entries(workloads, [500_000, 500_000])
        self.assertEqual(placed["ensembles"][1]["names"], ["s3queue"])

    def test_a_workload_wider_than_one_ensemble_cannot_be_placed(self):
        with self.assertRaises(ValueError):
            ensembles_needed([_w("too_big", 900_000)], 500_000)

    def test_agent_keeps_a_cluster_that_fits(self):
        plan = propose([_w("replication", 420_000)], 500_000)
        self.assertEqual(plan["action"], "keep")

    def test_agent_asks_for_a_second_ensemble(self):
        plan = propose(
            [_w("replication", 420_000), _w("s3queue", 300_000), _w("kafka", 160_000)], 500_000
        )
        self.assertEqual(plan["action"], "split")
        self.assertEqual(plan["ensembles"], 2)
        self.assertEqual(plan["overflow"], [])

    def test_agent_refuses_what_no_ensemble_can_hold(self):
        plan = propose([_w("huge", 900_000)], 500_000)
        self.assertEqual(plan["action"], "unplaceable")
        self.assertEqual(plan["overflow"], ["huge"])

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            pressure([_w("a", 1)], 0)
        with self.assertRaises(ValueError):
            split_entries([_w("a", 1)], [])


if __name__ == "__main__":
    unittest.main()
