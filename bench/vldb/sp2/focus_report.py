"""Recompute storage and matched ID clocks for the 1M sensitivity study."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

from audit import event, finish, references, verdict
from focus import schedule, stages
from prepare import require
from report import build_summary, verify


def metrics(records):
    counts = Counter(r["verdict"] for r in records)
    result = dict(statuses=dict(counts))
    if counts["verified"] == len(records):
        clocks = [r["ids_ns"] for r in records]
        result["ids_us"] = round(median(clocks) / 1000, 3)
        result["by_order_us"] = [round(median(r["ids_ns"] for r in records if r["order"] == order) / 1000, 3)
                                 for order in (1, -1)]
        result["wall_us"] = round(median(r["wall_ns"] for r in records) / 1000, 3)
    return result


def summarize(primary, receipt):
    primary = json.loads(gzip.decompress(primary))["1000000"]
    answers, _ = references(primary)
    rows = iter(map(json.loads, gzip.decompress(receipt).splitlines()))
    original = primary["trial"]
    graph = event(rows, "graph", graph=original[0]["graph"], boot=original[0]["boot"])["graph"]
    contract = event(rows, "contract")
    common = dict(original[1])
    common["limits"] = {k: v for k, v in common["limits"].items() if k != "scratch_limit"}
    require(contract == common, "focused controls changed")
    attempts, builds, groups = Counter(), defaultdict(list), defaultdict(lambda: defaultdict(list))
    fixed = {r["engine"]: r["files"] for r in original if r["event"] == "build"}
    for order, stage, name, flags, switches in stages():
        label = dict(stage=stage, engine=name, order=order)
        event(rows, "layout", flags=flags, **label)
        built = event(rows, "build", **label)
        builds[stage].append(built)
        if stage in ("main", "runs"):
            require(fixed[name] == built["files"], "endpoint snapshot changed")
        event(rows, "verify", **label)
        for switch, _ in switches:
            for phase, q in schedule():
                r = event(rows, "attempt", mode="ids", switch=switch, phase=phase, query=q, **label)
                outcome = verdict(r, answers[q])
                attempts[outcome] += 1
                if phase.startswith("0-"):
                    continue
                key = "q5b" if q == "q5b" else "q10_after_q5b" if phase.endswith("-1") else "q10_immediate"
                groups[f"{stage}-{switch}"][key].append(dict(r, verdict=outcome))
            event(rows, "worker", mode="ids", switch=switch, **label)
        event(rows, "unchanged", **label)
    finish(rows)
    return dict(sha256=sha256(receipt).hexdigest(), attempts=dict(attempts),
                storage={k: build_summary(v, graph["triples"]) for k, v in builds.items()},
                timing={arm: {key: metrics(records) for key, records in group.items()} for arm, group in groups.items()})


def replay(root, source=None):
    verify(root)
    archive = root / "focus.jsonl.gz"
    output = root / "focus.json"
    receipt = gzip.compress(source.read_bytes(), mtime=0) if source else archive.read_bytes()
    result = summarize((root / "observations.json.gz").read_bytes(), receipt)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if source:
        require(not archive.exists() and not output.exists(), "refuse to replace focused receipts")
        archive.write_bytes(receipt)
        output.write_text(text)
    require(text == output.read_text(), "stale focused report")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--seal", type=Path)
    args = parser.parse_args()
    replay(args.root, args.seal)
