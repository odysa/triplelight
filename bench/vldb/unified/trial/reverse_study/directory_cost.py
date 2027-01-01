"""Replay direct reverse lookup costs from mirrored, verified 100M proofs."""
import gzip
import hashlib
import json
from pathlib import Path

import full_packet

RECEIPT = Path(__file__).resolve().parents[4] / "results/unified-reverse-01/tier.json.gz"
PIN = "36d09de93abdd9fac60347010485ed40a8946393219db34d7c6e729aa14e4be2"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def address(query):
    op, args = next(iter(query.items()))
    if op == "scan" and args[0] is None and None not in args[1:]:
        return tuple(args[1:])
    if op == "reverse":
        return tuple(reversed(args))
    if op in ("count", "seek", "range") and len(args[1]) == 2:
        if args[0] == 3:
            return tuple(args[1])
        if args[0] == 5:
            return tuple(reversed(args[1]))
    return None


def replay(starts, queries):
    base, lists, tier = (starts[k] for k in ("D-fixed", "D-lists", "D-tier"))
    size = base["image"]["bytes"]
    fixed = [r["read_bytes"] for r in base["proof"]["log"][1:]]
    keys = list(map(address, queries))
    plans = {"fixed": (size, fixed)}
    for variant in (lists, tier):
        events = variant["proof"]["log"][1:]
        directory = {tuple(d["po"]): d for d in events[0]["extra"]["lists"]}
        require(size + 48 + sum(d["bytes"] for d in directory.values())
                == variant["image"]["bytes"], "framing")
        costs, solo, hits = [], [], set()
        for key, original, event in zip(keys, fixed, events, strict=True):
            meter = event["extra"]["reverse"]
            require(meter["lookups"] == int(key is not None), "lookup")
            require(meter["hits"] == int(key in directory), "hit")
            payload = event["read_bytes"] - 16 * meter["comparisons"]
            if key in directory:
                hits.add(key)
            else:
                require(payload == original, "miss changed shared cost")
            require(payload >= 0, "invalid payload")
            costs.append(event["read_bytes"])
            solo.append(payload + 16 * int(key is not None))
        plans[variant["arm"]] = variant["image"]["bytes"], costs
        require(len(hits) == 1, "single-entry projection needs exactly one demanded posting")
        hot = directory[next(iter(hits))]
        projected = size + 48 + hot["bytes"], solo
        require(plans.setdefault("solo-model", projected) == projected, "different projections")
        require(hot == max(directory.values(), key=lambda d: d["subjects"]),
                "demanded posting differs from largest")
    return plans


def main():
    raw = gzip.decompress(RECEIPT.read_bytes())
    require(hashlib.sha256(raw).hexdigest() == PIN, "archive changed")
    doc = json.loads(raw)
    full_packet.audit(doc)
    queries = full_packet.packet("target")["queries"]
    result = [replay({s["arm"]: s for s in doc["starts"] if s["trial"] == trial},
                     queries) for trial in (0, 1)]
    require(result[0] == result[1], "mirror mismatch")
    plans = result[0]
    print("arm image_bytes extra_bytes nominal_bytes worst_bytes over_1.5x_best extra_vs_best")
    best = [min(costs) for costs in zip(*(v[1] for v in plans.values()), strict=True)]
    for label, (size, costs) in plans.items():
        print(label, size, size-plans["fixed"][0], sum(costs), max(costs),
              sum(2*x > 3*y for x, y in zip(costs, best, strict=True)), sum(costs)-sum(best))


if __name__ == "__main__":
    main()
