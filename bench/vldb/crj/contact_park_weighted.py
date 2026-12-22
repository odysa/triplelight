"""Audit weighted path controls and the shared deadline SPARQL fixture."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from contact_demo import checksum, require
from contact_memory import PROOFS
from contact_memory_model import Receipts
from contact_memory_weighted import collect
import contact_mixed_weighted as prior
import contact_park as study
import contact_park_model as model
from contact_rent_yago import archive, read


class Trace(Receipts):
    """Expose the oracle's event chronology, including all null end events."""

    def __init__(self):
        super().__init__()
        self.rows = dict(
            v=1,
            strategy="meeting",
            plus=True,
            inverse=False,
            predicate_known=True,
            pairs=[],
            zero=[],
            events=[],
            decisions=[],
        )

    def cell(self, pair):
        super().cell(pair)
        self.rows["pairs"].append(list(pair))

    def event(self, pair, reverse, k, y, done=False):
        super().event(pair, reverse, k, y, done)
        self.rows["events"].append(
            [self.round, *pair, "r" if reverse else "f", pair[int(reverse)], k, y or None, done]
        )

    def verdict(self, label):
        super().verdict(label)
        self.rows["decisions"].append(
            [self.round, *self.rows["pairs"][-1], label, label != "exhaust"]
        )


def ids(t, bags):
    """Occupy the same ordered dictionary positions up to a strictly monotone relabeling."""
    keys = set(bags["source_ids"] + bags["target_ids"])
    for _, s, target, _, root, _, y, _ in t["events"]:
        keys.update((s, target, root, y))
    return sorted(keys - {None})


def fixture(name, policy):
    trace = Trace()
    model.simulate(name, 8, False, policy, None, trace)
    left, right, _ = model.graph(name, 8)
    bags = dict(
        source_ids=left,
        target_ids=right,
        source_weights=[1 + i % 3 for i in range(8)],
        target_weights=[1 + i % 5 for i in range(8)],
        count=model.count(name, 8),
    )
    return trace.rows, bags


def deadline(path, mode, query, *, reference=None):
    environment = {k: v for k, v in os.environ.items() if not k.startswith("TL_")}
    environment.update(
        TL_TEST_WEIGHTED_PATH="row-park",
        TL_CRJ="meeting",
        TL_CRJ_FACTOR=mode,
        TL_CRJ_SWEEP="row",
    )
    for key, suffix in dict(
        REPR_LOG="jsonl",
        CRJ_LOG="dispatch",
        CRJ_TRACE="trace",
        CRJ_FACTOR_LOG="stats",
        CRJ_TRACE_FACTORS="factors",
    ).items():
        environment["TL_" + key] = str(path / f"{mode}.{suffix}")
    test = "paths::weighted::weighted_reachability_counts_preserve_rdf_bags_and_dispatch"
    subprocess.run([query, "--exact", test, "--nocapture"], env=environment, check=True)

    def lines(suffix):
        return list(map(json.loads, (path / f"{mode}.{suffix}").read_bytes().splitlines()))

    cases = []
    for name, d, t, bag, stats in zip(
        ("cross", "cross", "cross-deep", "cross-deep"),
        lines("dispatch"),
        lines("trace"),
        lines("factors"),
        lines("stats"),
        strict=True,
    ):
        expected = fixture(name, reference or mode.removeprefix("contact-"))
        mapping = dict(zip(ids(t, bag), ids(*expected), strict=True))
        normalized = dict(bag)
        for field in ("source_ids", "target_ids"):
            normalized[field] = [mapping[x] for x in bag[field]]
        cases.append(
            dict(
                case=name,
                dispatch={k: v for k, v in d.items() if not k.endswith("_ns")},
                trace=prior.normalize(t, mapping),
                factors=normalized,
                stats=stats,
            )
        )
    return cases


def verify(data):
    require((data["source"], data["tree"]) == study.PANEL.pin, "different revision")
    require(set(data["plans"]) == set(study.ARMS), "missing plan")
    require(len(bytes.fromhex(data["query"])) == 32, "invalid worker hash")
    old = read(study.PRIOR / "weighted.json.gz")
    prior.verify(old)
    ref = old["plans"]["contact-mixed"]
    totals = {}
    for name, report in data["plans"].items():
        policy = name.removeprefix("contact-")
        require(report["hashes"] == ref["hashes"], "graph or trace changed")
        events = 0
        for original, sample in zip(ref["answers"], report["answers"], strict=True):
            d = sample["dispatch"]
            require(d["contact_policy"] == policy, "different policy")
            for key in ("count", "sweep"):
                require(original[key] == sample[key], "different context")
            study.accounting(d)
            base = original["dispatch"]
            # Diagnostic dispatches emit full traces instead of event
            # digests. Their SHA-256 was matched before inspecting work.
            if policy == "mixed":
                require(original == sample, "mixed dispatch drift")
            for key in (*PROOFS, "pairs", "contact_bulk"):
                if key != "frame_advances":
                    require(d[key] == base[key], f"different weighted {key}")
            require(not d.get("park_count"), "unexpected deferral in tiny fixture")
            events += d["events"]
        parked = 0
        for expected, case in zip(
            ("cross", "cross", "cross-deep", "cross-deep"), report["deadline"], strict=True
        ):
            require(case["case"] == expected, "incorrect case")
            d = case["dispatch"]
            require(d["contact_policy"] == policy and not d["fallback"], "wrong dispatch")
            study.accounting(d)
            t, bags = fixture(expected, policy)
            require((case["trace"], case["factors"]) == (t, bags), "wrong ordered SPARQL trace")
            stats = case["stats"]
            require(stats["count"] == bags["count"], "incorrect bag count")
            require(stats["scanned"] == d["pairs"] == len(t["pairs"]), "wrong decision count")
            require(stats["bulk"] == d["contact_bulk"] == 64 - d["pairs"], "wrong implicit count")
            require(d["events"] == len(t["events"]), "wrong event count")
            _, oracle = model.replay(expected, 8, False, policy)
            for key in study.COUNTERS:
                require(d.get("park_" + key, 0) == oracle["park_" + key], "wrong obligation")
            parked += d.get("park_count", 0)
        totals[name] = dict(
            tiny=len(report["answers"]),
            events=events,
            shared=len(report["deadline"]),
            parked=parked,
        )
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--capture", type=Path, nargs=3, metavar=("QUERY", "MIXED", "PARK"))
    args = parser.parse_args()
    if args.capture:
        worker, *dirs = args.capture
        with tempfile.TemporaryDirectory() as tmp:
            plans = {
                name: dict(collect(p), deadline=deadline(Path(tmp), name, worker.resolve()))
                for name, p in zip(study.ARMS, dirs, strict=True)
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
