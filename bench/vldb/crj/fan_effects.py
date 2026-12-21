"""Reconcile the same fan inputs, exact mask reuse and every paired loss."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from bridge_effects import cases
from deferred_effects import SHAPE
from producer_effects import compare
from trials import require


OBSERVE = ("mask_bytes", "mask_fills", "mask_hits", "mask_restricted", "mask_skipped")
TRAVERSAL = SHAPE + ("events", "edges", "seeks", "counts", "peak_bytes")
TREATMENTS = ("fan-single", "fan-exact", "fan-restrict")
PAIRS = [("main", "meeting"), ("meeting", "fan-plain"), ("main", "fan-restrict"),
         ("fan-single", "fan-exact"), ("fan-exact", "fan-restrict")]
PAIRS += [("fan-plain", arm) for arm in TREATMENTS]
PAIRS += [(arm, "relay-" + arm) for arm in ("fan-plain", *TREATMENTS[1:])]


def analyze(records, group):
    seen = {}
    reuse = {}
    arms = {}
    for arm, rows in records.items():
        if "fan" not in arm:
            continue
        ledger = arms[arm] = {}
        for sample in rows:
            key = sample["id"]
            b, = sample["batches"]
            kind = "relay-meeting" if arm.startswith("relay-") else "meeting"
            require(b["strategy"] == kind and not b["fallback"], "unexpected traversal")
            work = {k: b[k] for k in TRAVERSAL}
            require(seen.setdefault((kind, key), work) == work, "mask changed cursor work")
            cache = {k: b.get(k, 0) for k in OBSERVE}
            label = arm.removeprefix("relay-")
            require(reuse.setdefault((label, key), cache) == cache, "relay changed masks")
            require(0 <= cache["mask_restricted"] <= cache["mask_hits"]
                    <= cache["mask_skipped"] <= b["rows"], "invalid hit counters")
            if group != "fans" or label == "fan-plain":
                require(not any(cache.values()), "unplanned allocation")
            else:
                width = int(key.rsplit("-", 1)[1])
                family = key.split("-")[1]
                if label != "fan-restrict":
                    require(not cache["mask_restricted"], "unexpected contained hit")
                if family in ("wide", "fresh"):
                    require(not cache["mask_hits"], "unreusable")
                elif family == "subset" and label == "fan-restrict":
                    require(cache["mask_restricted"] == 3 * width // 4 and
                            cache["mask_fills"] == 1 and cache["mask_skipped"] == b["rows"] - 64,
                            "wrong restriction or skipped cells")
            ledger[key] = work | cache
    require(set(arms) == {"fan-plain", *TREATMENTS, "relay-fan-plain", "relay-fan-exact",
                          "relay-fan-restrict"}, "policies")
    return arms


def report(root, work):
    summary = json.loads((root / "summary.json").read_bytes())
    require(all(list(a["status"]) == ["ok"] for s in summary.values() for a in s["arms"].values()),
            "failed attempt")
    result = dict(attempts=sum(row["attempts"] for row in summary.values()))
    for name in ("tiny", "train", "held", "fans"):
        ids, http = [analyze(cases(root, work, name, mode), name) for mode in ("ids", "http")]
        require(ids == http, "interface changed work")
        result[name] = dict(totals={
            a: {k: sum(v[k] for v in rows.values())
                for k in ("rows", "pairs", "events", "edges", *OBSERVE[1:])} for a, rows in ids.items()})
        if name == "fans":
            result[name]["cache"] = {a: {key: {k: row[k] for k in OBSERVE} for key, row in ids[a].items()}
                                     for a in TREATMENTS}
        if name in ("fans", "held"):
            for mode in ("ids", "http"):
                values = summary[f"{name}-{mode}-timed"]["query_ms_or_status"]
                result[name][mode] = {a + "/" + b: compare(values, a, b) for a, b in PAIRS}
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(report(Path(sys.argv[1]), Path(tmp)), indent=2))
