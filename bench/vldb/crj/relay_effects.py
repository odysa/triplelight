"""Check passive reuse against eager and shared posting controls on both interfaces."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from bridge_effects import cases
from deferred_effects import SHAPE, dispatch
from producer_effects import compare
from trials import require


SHARED = ("union-meeting", "seal-meeting", "arena-seal-meeting")
EAGER = tuple(prefix + base for base in ("paired", "meeting") for prefix in ("", "closure-", "relay-"))
EXTRA = ("sealed", "relayed", "items", "edge_items", "reused", "reused_edges")
FIELDS = ("events", "edges", "rounds", "seeks", "counts") + EXTRA
PAIRS = [(base, "closure-" + base) for base in ("paired", "meeting")]
PAIRS += [(p + base, "relay-" + base) for base in ("paired", "meeting") for p in ("", "closure-")]
PAIRS += [("main", "meeting"), ("main", "relay-meeting"), ("meeting", "union-meeting"),
          ("union-meeting", "seal-meeting"), ("seal-meeting", "arena-seal-meeting"),
          ("arena-seal-meeting", "relay-meeting")]


def check(rows):
    by_arm = {a: dispatch(rows[a], EXTRA) for a in EAGER + SHARED}
    for key, control in by_arm["meeting"].items():
        for arm, group in by_arm.items():
            b = group[key]
            require(all(b[k] == control[k] for k in SHAPE if k != "rounds"), "different demand")
            require(0 <= b["edges"] <= b["events"] and b["counts"] == control["counts"], "traversal")
            require(b.get("sealed", 0) + b.get("relayed", 0) <= b["pairs"], "duplicate proof")
            if arm in SHARED:
                require(b["items"] == b["seeks"] == 2*b["rounds"]
                        and b["events"] == b["seeks"] + b["reused"]
                        and b["edges"] == b["edge_items"] + b["reused_edges"], "posting conservation")
            else:
                require(b["seeks"] == b["events"] == 2*b["rounds"], "unshared round")
                require(arm.startswith("relay-") or not b.get("relayed"), "unexpected positive proof")
        require(by_arm["seal-meeting"][key] == by_arm["arena-seal-meeting"][key], "arena changed work")
    return by_arm


def report(root, work):
    summary = json.loads((root / "summary.json").read_bytes())
    require(all(list(a["status"]) == ["ok"] for s in summary.values() for a in s["arms"].values()),
            "incomplete comparison")
    result = {}
    for name in ("tiny", "train", "held", "tails", "tradeoff", "residuals"):
        ids, http = [check(cases(root, work, name, mode)) for mode in ("ids", "http")]
        require(ids == http, "work drift across interfaces")
        result[name] = {"totals": {a: {k: sum(v.get(k, 0) for v in rows.values()) for k in FIELDS}
                                   for a, rows in ids.items()}}
        if name in ("tiny", "train"):
            continue
        for mode in ("ids", "http"):
            values = summary[f"{name}-{mode}-timed"]["query_ms_or_status"]
            result[name][mode] = {a + "/" + b: compare(values, a, b) for a, b in PAIRS}
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(report(Path(sys.argv[1]), Path(tmp)), indent=2))
