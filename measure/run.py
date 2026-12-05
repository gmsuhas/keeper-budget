"""Measure the dedup entries one replicated insert leaves in Keeper.

Runs one ClickHouse server with an embedded Keeper. For each view count it
creates a source table and that many chained materialized views, inserts
distinct blocks, and counts the children of every deduplication_hashes
directory.

The model predicts one window per destination and a flat cap: past the window,
more inserts do not add entries. The script records the count and the
prediction. It does not delete a disagreement.
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from budget import kept_entries

ROOT = Path(__file__).resolve().parents[1]
BINARY = os.environ.get("CLICKHOUSE", str(Path.home() / ".aki/aki_workspace/attribute-promotion/clickhouse"))
WINDOW = 20
# The cleanup thread waits cleanup_delay_period (30s) plus up to
# cleanup_delay_period_random_add (10s) of jitter, and one pass has to finish.
# 45s can lose that race. 90s covers the worst case with margin.
CLEANUP_WAIT = 90
VIEWS = [0, 1, 3]


def server(data: Path):
    (data / "data").mkdir(parents=True)
    # The embedded Keeper and the server that uses it must agree on a port,
    # and a fixed one collides with a previous run. Pick a free one.
    import socket
    def free_port():
        sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close(); return port
    keeper_port, raft_port, interserver_port = free_port(), free_port(), free_port()
    config = (ROOT / "measure" / "server.xml").read_text().replace("/var/lib/clickhouse/", str(data / "data") + "/")
    # The client port, the raft port, and the server port must all differ.
    config = config.replace("KEEPER_PORT", str(keeper_port)).replace("RAFT_PORT", str(raft_port)).replace("INTERSERVER_PORT", str(interserver_port))
    (data / "server.xml").write_text(config)
    log = data / "server.log"
    handle = log.open("w")
    proc = subprocess.Popen(
        [BINARY, "server", "--config-file", str(data / "server.xml")],
        stdout=handle, stderr=subprocess.STDOUT, text=True,
    )
    port = None
    for _ in range(600):
        if proc.poll() is not None:
            raise RuntimeError(log.read_text()[-2000:])
        text = log.read_text(errors="replace")
        for line in text.splitlines():
            if "Listening for native protocol" in line and "127.0.0.1" in line:
                port = int(line.rsplit(":", 1)[-1].strip().rstrip("."))
        if port:
            return proc, port, handle
        time.sleep(0.1)
    proc.kill()
    raise RuntimeError("server did not listen: " + log.read_text()[-2000:])


def query(port, sql):
    result = subprocess.run(
        [BINARY, "client", "--port", str(port), "--query", sql],
        check=False, capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout.strip()


def setup(port, views):
    # A Replicated database supplies the {uuid} and {shard} macros, and it
    # puts table metadata under /clickhouse/tables, which is the layout the
    # demand reader expects.
    window = f"SETTINGS replicated_deduplication_window = {WINDOW}"
    query(port, "DROP DATABASE IF EXISTS m SYNC")
    query(port, "CREATE DATABASE m ENGINE = Replicated('/clickhouse/databases/m', '{shard}', '{replica}')")
    query(port, f"CREATE TABLE m.src (id UInt64, v UInt64) ENGINE = ReplicatedMergeTree ORDER BY id {window}")
    for index in range(views):
        query(port, f"CREATE TABLE m.dst{index} (id UInt64, v UInt64) ENGINE = ReplicatedMergeTree ORDER BY id {window}")
        query(port, f"CREATE MATERIALIZED VIEW m.mv{index} TO m.dst{index} AS SELECT * FROM m.src")


def insert_blocks(port, count, start=0):
    # One statement per row, because a multi-row statement is one block and
    # one hash. One persistent connection: a fresh client process per
    # statement is slow enough that the cleanup thread fires mid-burst and
    # trims the directory before the count is read.
    sql = "\n".join(f"INSERT INTO m.src VALUES ({start + i},{start + i});" for i in range(count))
    result = subprocess.run(
        [BINARY, "client", "--port", str(port), "--multiquery"],
        input=sql, capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())



def table_paths(port, views):
    # The default replicated path embeds the table uuid, so read it back
    # rather than constructing it.
    names = ",".join(["'src'"] + [f"'dst{index}'" for index in range(views)])
    listing = query(port, f"SELECT table, zookeeper_path FROM system.replicas WHERE table IN ({names})")
    found = {}
    for line in listing.splitlines():
        if not line.strip():
            continue
        name, path = line.split("\t")
        found[name] = path
    return found


def count_entries(port, views):
    per_path = {}
    for name, path in table_paths(port, views).items():
        hashes = path + "/deduplication_hashes"
        per_path[hashes] = int(query(port, f"SELECT count() FROM system.zookeeper WHERE path = '{hashes}'"))
    return per_path


def run_case(port, views):
    setup(port, views)
    # One block per statement, half a window of them. Each should be kept.
    insert_blocks(port, WINDOW // 2)
    under = count_entries(port, views)
    # Three times the window. The count is not capped at insert time.
    insert_blocks(port, WINDOW * 3, start=WINDOW // 2)
    before_cleanup = count_entries(port, views)
    # The cleanup thread runs on cleanup_delay_period, 30s by default, and
    # only then trims each directory back to the window.
    time.sleep(CLEANUP_WAIT)
    after_cleanup = count_entries(port, views)
    predicted = kept_entries(1, views, True, WINDOW)
    # Two passes: half a window, then three windows. Both land before the
    # cleanup thread runs, so the pre-cleanup count is their sum, not the
    # second pass alone.
    inserted = WINDOW // 2 + WINDOW * 3
    return {
        "views": views,
        "window": WINDOW,
        "inserted": inserted,
        "predicted_steady": predicted,
        "predicted_before_cleanup": kept_entries(1, views, True, 1) * inserted,
        "entries_before_cleanup": sum(before_cleanup.values()),
        "entries_after_cleanup": sum(after_cleanup.values()),
        "capped_after_cleanup": sum(after_cleanup.values()) == predicted,
    }


def query_version(binary):
    result = subprocess.run([binary, "--version"], capture_output=True, text=True)
    # "ClickHouse local version 26.12.1.1077 (official build)." -> "26.12.1.1077"
    for token in (result.stdout + result.stderr).split():
        if token[:1].isdigit() and token.count(".") >= 2:
            return token
    return "unknown"


def main():
    data = ROOT / "results" / "measure"
    if data.exists():
        shutil.rmtree(data)
    proc, port, handle = server(data)
    cases = []
    try:
        for views in VIEWS:
            cases.append(run_case(port, views))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        handle.close()
    version = query_version(BINARY)
    report = {
        "clickhouse_version": version,
        "window": WINDOW,
        "inserted": WINDOW // 2 + WINDOW * 3,
        "cleanup_wait_seconds": CLEANUP_WAIT,
        "cases": cases,
    }
    out = ROOT / "results" / "measured.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    for case in cases:
        print(f"views {case['views']}: predicted {case['predicted_before_cleanup']} -> {case['predicted_steady']}, "
              f"measured {case['entries_before_cleanup']} -> {case['entries_after_cleanup']}")


if __name__ == "__main__":
    main()
