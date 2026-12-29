"""Validate the ordered list trial and recompute its comparison tables offline."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chart
import provenance
import receipts
import scores


def outputs(data, report):
    return report.tables() | {
        "coverage.tsv": receipts.coverage(data[2]),
        "ratios.svg": chart.draw(report),
    }


def export(destination, data, report, tables):
    destination.mkdir()
    for name, body in tables.items():
        with (destination / name).open("xb") as fp:
            fp.write(body)
    for name, make in (
        ("assignments.tsv", receipts.assignments),
        ("requests.tsv", lambda: scores.render(report.requests)),
        ("actions.tsv", lambda: scores.render(report.actions)),
        ("expanded.tsv", lambda: receipts.expanded(data)),
    ):
        with (destination / name).open("xb") as fp:
            fp.write(make())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="test malformed receipts, schedule, exact thresholds and patch checks",
    )
    parser.add_argument(
        "--source",
        type=Path,
        metavar="DIR",
        help="rebuild ordered responses from generated DIR/inputs",
    )
    parser.add_argument(
        "--code",
        type=Path,
        metavar="TREE",
        help="verify pristine or patched source tree without changing files",
    )
    parser.add_argument(
        "--output",
        type=Path,
        metavar="NEW",
        help="write all tables, including every query and action, to a fresh directory",
    )
    args = parser.parse_args()
    provenance.records()
    data = receipts.load()
    observed = receipts.validate(*data, source=args.source)
    report = scores.score(observed)
    tables = outputs(data, report)
    for name, body in tables.items():
        receipts.require((receipts.HERE / name).read_bytes() == body, f"recomputed {name} differs")
    if args.source is not None:
        import proof

        proof.verify(args.source, data[0], observed.diagnostics)
        print("Verified graph, query forms, answer geometry, sorted terms and serialized bytes.")
    if args.code is not None:
        provenance.tree(args.code)
        print(
            "Verified the paired source patch, both harnesses and the 612-file source fingerprint."
        )
    if args.self_test:
        import adjacency
        import guards

        adjacency.verify()
        print("Checked 22,260 small incidence and order cases against direct expansion.")
        count = guards.test(data, report)
        print(f"Rejected {count} mutations. Schedule and exact boundary checks passed.")
    if args.output is not None:
        export(args.output, data, report, tables)
    print("Verified 2,560 diagnostic and 20,480 measured calls with zero timeouts or mismatches.")
    print("API   pass    pair     total       p99       RSS  matched losses  missed limits")
    for row, bad in zip(report.screens, report.adverse, strict=True):
        print(
            f"{row['api']:<5} {row['phase']:<7} {row['pair']:<4} {row['total']:9.6f} "
            f"{row['p99']:9.6f} {row['rss']:9.6f} {bad['paired_losses']:12}/160  {row['failed']}"
        )
    result = "passed" if all(x["passed"] for x in report.screens if x["primary"]) else "failed"
    print(f"Reproduced all 24 comparisons. The registered L/M speed screen {result}.")


if __name__ == "__main__":
    main()
