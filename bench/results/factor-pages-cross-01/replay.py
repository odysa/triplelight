"""Offline table reproduction. No measurements, external data or third-party modules."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import contract as p
import rollup


def replay(destination, runs=("pilot", "full")):
    destination.mkdir()
    studies = {}
    for run in runs:
        packet, hooks = p.read(run)
        cases, records = audit.checked(run, packet, hooks)
        pairs = list(audit.matched(records))
        audit.reproduce(destination / run, run, cases, records, pairs, packet["inventory"])
        studies[run] = cases, records, hooks, pairs
    rollup.render(destination / "results", studies)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: replay.py NEW_DIRECTORY")
    replay(Path(sys.argv[1]))
