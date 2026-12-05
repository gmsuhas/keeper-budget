import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import unittest

from agent import propose
from demand import as_workloads, collect, workload_of


class DemandTest(unittest.TestCase):
    def test_a_table_path_names_its_workload(self):
        self.assertEqual(workload_of("/clickhouse/tables/uuid1/log"), "clickhouse/tables")
        self.assertEqual(workload_of("/s3queue/events/processed"), "s3queue/events")

    def test_shared_paths_are_not_a_workload(self):
        self.assertIsNone(workload_of("/clickhouse"))
        self.assertIsNone(workload_of(""))

    def test_only_commits_decide_the_cost(self):
        rows = [
            {"path": "/clickhouse/tables/a/x", "op": "Multi"},
            {"path": "/clickhouse/tables/a/y", "op": "Get"},
            {"path": "/clickhouse/tables/a/z", "op": "Create"},
            {"path": "/s3queue/events/p", "op": "Set"},
        ]
        found = {item["name"]: item for item in collect(rows)}
        self.assertEqual(found["clickhouse/tables"]["requests"], 3)
        self.assertEqual(found["clickhouse/tables"]["commits"], 2)
        self.assertEqual(found["s3queue/events"]["commits"], 1)

    def test_the_heaviest_workload_comes_first(self):
        rows = [{"path": "/s3queue/events/p", "op": "Set"}] * 5
        rows += [{"path": "/clickhouse/tables/a/x", "op": "Multi"}] * 2
        ordered = collect(rows)
        self.assertEqual(ordered[0]["name"], "s3queue/events")

    def test_the_agent_reads_measured_demand(self):
        rows = [{"path": "/clickhouse/tables/a/x", "op": "Multi"}] * 600
        rows += [{"path": "/s3queue/events/p", "op": "Create"}] * 500
        plan = propose(as_workloads(rows), 700)
        self.assertEqual(plan["action"], "split")
        self.assertEqual(plan["ensembles"], 2)


if __name__ == "__main__":
    unittest.main()
