"""Render the budget for every fixture case."""

import json
from pathlib import Path

from budget import WINDOW_NEW, WINDOW_OLD, compare

ROOT = Path(__file__).resolve().parents[1]


def load_cases():
    return json.loads((ROOT / "fixtures" / "cases.json").read_text())


def build():
    spec = load_cases()
    rows = []
    for case in spec["cases"]:
        rows.append({"case": case, "result": compare(case)})
    return {
        "window_old": WINDOW_OLD,
        "window_new": WINDOW_NEW,
        "rows": rows,
    }


def render(report):
    lines = []
    lines.append(f"window {report['window_old']} -> {report['window_new']}")
    lines.append("")
    header = f"{'case':<14}{'dest':>6}{'writes/insert':>16}{'writes/s':>12}{'kept':>12}{'x writes':>10}"
    lines.append(header)
    for row in report["rows"]:
        after = row["result"]["after"]
        ratio = row["result"]["ratio"]["writes_per_insert"]
        shown = "-" if ratio is None else f"{ratio:.0f}"
        lines.append(
            f"{after['name']:<14}{after['destinations']:>6}{after['writes_per_insert']:>16}"
            f"{after['writes_per_second']:>12}{after['kept_entries']:>12}{shown:>10}"
        )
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
