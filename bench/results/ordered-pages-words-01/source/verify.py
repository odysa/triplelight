"""Check public source and projection commitments. No TripleLight engine is started."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import design
import pages
import patch
from pages import HERE, require


# Historical merged ARQ checks after rerunning failed shards, in public request order.
ARQ_JOINED = {
    "random": "4f1134b2713ff8b46e302c5fe50f751169a97b1119e1281acaf6933506a6d4f6",
    "stress": "796a525601f0bdcf920318653c728c133e83c2881a06921aeb46dc49f97ee3bf",
    "deep": "30ddd097db4f39380f57976339f6cf3997c23a408bebe6e1cdd10bca24a917ed",
}


def manifests():
    names = set()
    for line in (HERE / "SHA256SUMS").read_text("ascii").splitlines():
        pin, name = line.split("  ", 1)
        require(Path(name).name == name and name not in names, "manifest path")
        names.add(name)
        require(pages.file_hash(HERE / name) == pin, f"changed file {name}")
    require(
        names
        == {p.name for p in HERE.iterdir() if p.is_file() and p.name != "SHA256SUMS"},
        "source inventory",
    )
    measurements = HERE.parent / "measurements/answers.tsv"
    if measurements.exists():
        require(
            pages.file_hash(measurements) == pages.ANSWERS, "answer ledger disagreement"
        )


def plan(panel):
    return {
        "panel": panel,
        "requests": pages.REQUESTS[panel],
        "rosters": [design.roster(panel, b) for b in range(-1, 10)],
        "diagnostic": [s._asdict() for s in design.schedule(True)],
        "timed": [s._asdict() for s in design.schedule(False)],
    }


def reference(folder, requests):
    require(
        (folder / "status.tsv").read_bytes() == pages.status(requests),
        "ARQ status rows",
    )
    expected = (
        f"ARQ 5.4.0\t{len(requests)}\t{pages.digest(pages.status(requests))}\n".encode(
            "ascii"
        )
    )
    require((folder / "complete").read_bytes() == expected, "incomplete ARQ comparison")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--results",
        type=Path,
        default=pages.RESULTS,
        help="bench/results containing ordered-groups-01",
    )
    p.add_argument(
        "--repository", type=Path, help="Git repository containing the public base"
    )
    p.add_argument(
        "--graph",
        type=Path,
        help="recompute all ordered answers and stress starts from work.nt",
    )
    p.add_argument(
        "--output",
        type=Path,
        help="materialize public requests and assignments in a fresh directory",
    )
    p.add_argument(
        "--arq", nargs=2, metavar=("PANEL", "DIRECTORY"), action="append", default=[]
    )
    args = p.parse_args()
    manifests()
    patch.read()
    if args.repository:
        patch.verify(args.repository)
        print(
            "Verified all 22 patch entries against the base and reconstructed tree",
            patch.TREE,
        )
    panels = pages.build(args.results)
    for label, records in panels.items():
        require(
            pages.digest(pages.status(records)) == ARQ_JOINED[label],
            "joined ARQ status",
        )
        print(f"{label} matched {len(records)} query texts and reference commitments.")
    if args.graph:
        import graph

        n = graph.verify(args.graph, args.results, panels)
        print(
            f"Graph replay verified {n} ordered pages, all remap counts and 40 stress maxima."
        )
    else:
        print(
            "Graph replay omitted. Use --graph with the regenerated work.nt for independent answers."
        )
    for label, folder in args.arq:
        reference(Path(folder), panels[label])
        print(f"{label} matched the ARQ comparison.")
    if args.output:
        args.output.mkdir()
        for panel, requests in panels.items():
            folder = args.output / panel
            pages.export(folder, requests)
            (folder / "plan.json").write_text(
                json.dumps(plan(panel), sort_keys=True, indent=2) + "\n",
                encoding="ascii",
            )


if __name__ == "__main__":
    main()
