"""Check all ordinary and shared-deadline weighted cases against the previous replay."""

import argparse
from pathlib import Path
import tempfile

from contact_demo import checksum, require
from contact_memory_weighted import collect
import contact_park_weighted as old
from contact_rent_yago import archive, read
import contact_thread as study
from contact_thread_units import replay


def verify(data):
    require((data["source"], data["tree"]) == study.PANEL.pin, "wrong source")
    require(len(bytes.fromhex(data["query"])) == 32, "invalid worker")
    require(set(data["plans"]) == set(study.ARMS), "missing weighted plan")
    prior = read(study.PRIOR / "weighted.json.gz")
    old.verify(prior)
    totals = {}
    for mode, report in data["plans"].items():
        policy = mode.removeprefix("contact-")
        ref = prior["plans"]["contact-park" if policy == "thread" else mode]
        require(report["hashes"] == ref["hashes"], "changed graph, factors, tape or count")
        for part in ("answers", "deadline"):
            for r, b in zip(report[part], ref[part], strict=True):
                require(dict(r, dispatch=None) == dict(b, dispatch=None), "changed weighted answer")
                d = r["dispatch"]
                require(d["contact_policy"] == policy, "wrong worker")
                study.compare(d, b["dispatch"])
                if policy == "thread" and part == "deadline":
                    _, _, radix = replay(r["case"], 8, False, policy)
                    for k in ("drains", "passes", "moved"):
                        require(d["thread_" + k] == radix[k], "wrong weighted queue work")
        totals[mode] = (len(report["answers"]), len(report["deadline"]))
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument(
        "--capture", nargs=4, type=Path, metavar=("QUERY", "MIXED", "PARK", "THREAD")
    )
    args = parser.parse_args()
    if args.capture:
        worker, *roots = args.capture
        with tempfile.TemporaryDirectory() as tmp:
            plans = {
                name: dict(
                    collect(root),
                    deadline=old.deadline(
                        Path(tmp),
                        name,
                        worker.resolve(),
                        reference="mixed" if name == "contact-mixed" else "park",
                    ),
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
