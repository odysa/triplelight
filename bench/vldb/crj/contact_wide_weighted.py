"""Verify decoded and raw weighted paths against the earlier full-trace captures."""

import argparse
from pathlib import Path
import tempfile

from contact_demo import checksum, require
from contact_memory_weighted import collect
from contact_park_weighted import deadline
from contact_rent_yago import archive, read
import contact_thread_weighted as previous
import contact_wide as study


def verify(data):
    require((data["source"], data["tree"]) == study.PANEL.pin, "wrong native source")
    require(len(bytes.fromhex(data["query"])) == 32, "wrong worker digest")
    require(set(data["plans"]) == set(study.ARMS), "wrong weighted policies")
    prior = read(study.PRIOR / "weighted.json.gz")
    previous.verify(prior)
    reference = prior["plans"]["contact-thread"]
    totals = {}
    for mode, runs in data["plans"].items():
        require(runs["hashes"] == reference["hashes"], "graph, factors, counts or trace changed")
        for key in ("answers", "deadline"):
            for row, ref in zip(runs[key], reference[key], strict=True):
                require(dict(row, dispatch=None) == dict(ref, dispatch=None), "answer drift")
                require(
                    row["dispatch"]["contact_policy"] == mode.removeprefix("contact-"), "wrong plan"
                )
                study.compare(row["dispatch"], ref["dispatch"])
        totals[mode] = (len(runs["answers"]), len(runs["deadline"]))
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--capture", nargs=3, type=Path, metavar=("WORKER", "THREAD", "WIDE"))
    args = parser.parse_args()
    if args.capture:
        worker, *roots = args.capture
        with tempfile.TemporaryDirectory() as tmp:
            plans = {
                name: dict(
                    collect(root),
                    deadline=deadline(Path(tmp), name, worker.resolve(), reference="park"),
                )
                for name, root in zip(study.ARMS, roots, strict=True)
            }
        archive(
            dict(
                source=study.SOURCE,
                tree=study.TREE,
                query=checksum(worker.read_bytes()),
                plans=plans,
            ),
            args.archive,
        )
    print(verify(read(args.archive)))


if __name__ == "__main__":
    main()
