"""Audit observed calls and reproduce the fixed ordered projection comparison offline."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chart
import receipts
import summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--self-test", action="store_true", help="run in-memory rejection and boundary tests"
    )
    parser.add_argument(
        "--source",
        type=Path,
        metavar="DIR",
        help="verify inputs in DIR/inputs and reconstruct both answer digests",
    )
    parser.add_argument(
        "--output",
        type=Path,
        metavar="NEW",
        help="write tables, assignment order, all form and action summaries and SVG to a fresh directory",
    )
    args = parser.parse_args()
    data = receipts.load()
    trial = receipts.validate(*data, source=args.source)
    report = summaries.summarize(trial)
    svg = chart.draw(report)
    derived = report.tables() | {"ratios.svg": svg}
    for name, raw in derived.items():
        receipts.require((receipts.HERE / name).read_bytes() == raw, f"{name} differs from replay")
    if args.source is not None:
        import proof

        proof.verify(args.source, data[0], trial.diagnostics)
        print("Graph, queries, geometry, ordered terms and full JSON match.")
    if args.self_test:
        import guards

        guards.self_test(data, report, svg)
        print("Mutation, threshold, coverage and chart checks passed.")
    if args.output is not None:
        args.output.mkdir()
        output = derived | report.details() | {"assignments.tsv": receipts.assignments()}
        for name, raw in output.items():
            with (args.output / name).open("xb") as f:
                f.write(raw)
    print("Verified 5120 diagnostic calls, 40960 timed calls and 128 timed workers.")
    print("API   pass    pair     total       p99       RSS  losses  result")
    for x in report.screens:
        if x["primary"] or not x["passed"]:
            result = "pass" if x["passed"] else "miss " + x["failed"]
            print(
                f"{x['api']:<5} {x['phase']:<7} {x['pair']:<4} {x['total']:9.6f}"
                f" {x['p99']:9.6f} {x['rss']:9.6f} {x['losses']:7}  {result}"
            )
    print("Reproduced all 24 contrasts and their block, roster and mirror deletions.")


if __name__ == "__main__":
    main()
