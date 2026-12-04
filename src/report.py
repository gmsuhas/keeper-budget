"""Render the entries kept for every fixture case, and the placement."""

import json
from pathlib import Path

from agent import propose
from budget import WINDOW_NEW, WINDOW_OLD, compare

ROOT = Path(__file__).resolve().parents[1]


def build():
    spec = json.loads((ROOT / "fixtures" / "cases.json").read_text())
    demand = json.loads((ROOT / "fixtures" / "demand.json").read_text())
    rows = [{"case": case, "result": compare(case)} for case in spec["cases"]]
    return {
        "window_old": WINDOW_OLD,
        "window_new": WINDOW_NEW,
        "entry_limit": demand["entry_limit"],
        "rows": rows,
        "placement": propose(demand["workloads"], demand["entry_limit"]),
    }


def render(report):
    lines = [f"dedup window {report['window_old']} -> {report['window_new']}", ""]
    lines.append(f"{'case':<14}{'dest':>6}{'partitions':>12}{'kept before':>14}{'kept after':>14}{'x':>6}")
    for row in report["rows"]:
        after = row["result"]["after"]
        before = row["result"]["before"]["kept_entries"]
        ratio = row["result"]["kept_ratio"]
        shown = "-" if ratio is None else f"{ratio:.0f}"
        lines.append(
            f"{after['name']:<14}{after['destinations']:>6}{after['partitions']:>12}"
            f"{before:>14}{after['kept_entries']:>14}{shown:>6}"
        )
    lines.append("")
    placement = report["placement"]
    lines.append(
        f"one ensemble holds {report['entry_limit']} dedup entries. "
        f"placement: {placement['action']} ({placement['reason']})"
    )
    for index, ensemble in enumerate(placement.get("plan", []), start=1):
        names = ", ".join(ensemble["names"]) or "empty"
        lines.append(f"  ensemble {index}: {names} ({ensemble['held']}/{ensemble['limit']})")
    return "\n".join(lines)


def main():
    report = build()
    text = render(report)
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2))
    (out / "report.txt").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
