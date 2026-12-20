"""Compare sorted-prefix certificates to one-event deferral in each direction."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from bridge_effects import cases
from corpus_deferred import EXTRA, FENCES, check_fence, nested
from deferred_effects import SHAPE, WORK, dispatch
from producer_effects import compare
from trials import require


def check(rows):
    by_arm = {arm: dispatch(rows[arm], EXTRA) for arm in FENCES}
    for key, eager in by_arm["meeting"].items():
        group = {arm: samples[key] for arm, samples in by_arm.items()}
        nested(group)
        for arm, b in group.items():
            require(all(eager[k] == b[k] for k in SHAPE), "changed logical prefix")
            owed = b.get("deferred", 0) - b.get("repaid", 0)
            require(0 <= owed <= b.get("deferred", 0) <= b["rounds"], "invalid debt")
            require(b["events"] + owed == 2 * eager["rounds"], "event conservation")
            for k in ("seeks", "edges"):
                require(0 <= eager[k] - b[k] <= owed, "prefix drift")
            if arm.startswith("fence-"):
                check_fence(arm, b, eager["counts"])
            else:
                require(b["counts"] == eager["counts"], "baseline count")
    return by_arm


def report(root, work):
    summary = json.loads((root / "summary.json").read_bytes())
    require(all(list(a["status"]) == ["ok"] for s in summary.values() for a in s["arms"].values()),
            "incomplete trials")
    result = {}
    for name in ("tiny", "train", "held"):
        ids, http = [check(cases(root, work, name, m)) for m in ("ids", "http")]
        require(ids == http, "interface disagreement")
        totals = {arm: {k: sum(r.get(k, 0) for r in samples.values()) for k in WORK + EXTRA[:-1]}
                  for arm, samples in ids.items()}
        for arm, samples in ids.items():
            totals[arm]["max_lag"] = max(r.get("max_lag", 0) for r in samples.values())
        result[name] = dict(totals=totals)
        if name == "held":
            for mode in ("ids", "http"):
                values = summary[f"{name}-{mode}-timed"]["query_ms_or_status"]
                result[name][mode] = {
                    a: compare(values, "defer-" + a.rsplit("-", 1)[1], a)
                    for a in FENCES if a.startswith("fence-")}
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(report(Path(sys.argv[1]), Path(tmp)), indent=2))
