"""Report every paired median, check same-slot event dominance and audit the K=4 cuts."""
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from check_trials import inspect
from replay_campaign import unpack
from trials import require


def validate_strips(root, binaries, retire):
    arm = "retirement" if retire else "restart"
    run = json.loads((root / f"{arm}.json").read_bytes())
    require(run["revision"] == "f30cb0c84c79a76849c5363f67652616b8f6b31c" and
            run["strip_retire"] is retire and run["slots"] == 4, "strip build or cap drift")
    for mode, name in (("ids", "wdbench-ids"), ("http", "triplelight")):
        require(run["binaries"][name] == binaries[mode]["release"], "different worker")
    families = "common decoy split negative inverse diagonal skew transposed replay".split()
    expected = set(product(families, ("retire", "hub", "two"), ("ids", "http")))
    seen = {}
    for a in run["attempts"]:
        name = a["family"], a["policy"]
        expected.remove((*name, a["mode"]))
        require(a["size"] == 13 and a["status"] == "verified", "wrong size or incomplete replay")
        x = a["metrics"]
        cost, opt = x["work"], x["opt"]
        require(x["slots"] == 4 and x["peak_cursors"] <= 4 and x["strip_retire"] is retire,
                "wrong cursor schedule")
        require(a["events"] == cost == a["rounds"] * 2 and opt > 0 and
                x["ratio"] == str(Fraction(cost, opt)), "work or ratio mismatch")
        require(opt <= cost <= 2 * min(x["strip_opt"], x["truncated"]) and
                max(x["strip_opt"], x["truncated"]) <= x["active_copy"] <= x["strips"] * opt,
                "strip inequality failed")
        record = a["typed"], x
        require(seen.setdefault(name, record) == record, "interfaces disagree")
    require(not expected, "missing strip cases")
    return seen


def strips(root):
    binaries = json.loads((root / "campaign.json").read_bytes())["binaries"]
    baseline, treatment = (validate_strips(root, binaries, r) for r in (False, True))
    effects = {}
    for f, p in baseline:
        (t, a), (u, b) = baseline[f, p], treatment[f, p]
        require(t == u and a["opt"] == b["opt"], "different global demand")
        effects[f"{f}/{p}"] = dict(opt=a["opt"], restart=a["work"], retire=b["work"],
                                    restart_ratio=a["ratio"], retire_ratio=b["ratio"])
    return effects


def compare(timings):
    arms = timings["query_ms_or_status"]
    main = arms["main"]
    require(list(main) == timings["common"], "the published full comparison requires every case")
    result = {}
    for name, values in arms.items():
        if name == "main":
            continue
        speedup = {q: round(main[q] / values[q], 8) for q in main}
        result[name] = dict(wins=sum(values[q] < main[q] for q in main),
                            losses=[q for q in main if values[q] > main[q]],
                            over_10_percent_slower=[q for q in main if values[q] > main[q] * 1.10],
                            speedup=speedup)
    return result


def events(root, work, mode):
    destination = work / mode
    unpack(root / f"returns-{mode}-diagnostic", destination)
    manifest, arms = inspect(destination)
    rows = {}
    for arm, samples in arms.items():
        if not (arm.startswith("diagonal-") or arm == "auto"):
            continue
        for r in samples:
            record, = r["batches"]
            require(not record["fallback"], "unexpected fallback")
            rows.setdefault(r["id"], {})[arm] = {key: record[key] for key in
                ("eligible", "events", "edges", "gap_hits", "walk_hits", "pruned_edges", "peak_bytes")}
    for name, row in rows.items():
        family, n = name.split("-")
        for arm, metric in row.items():
            require(metric["events"] <= row["diagonal-base"]["events"], "event dominance failed")
        pruned = row["diagonal-prune"]
        require(row["auto"] == pruned, "auto chose a different path")
        if family in ("ring", "inverse", "bag", "line", "endpoint", "loops"):
            require(pruned["eligible"] and pruned["events"] <= 4 * int(n), "linear envelope exceeded")
    require(list(rows) == list(manifest["query_sha256"]), "missing workload")
    return rows


def run(root):
    campaigns = json.loads((root / "summary.json").read_bytes())
    timings = {k: compare(v) for k, v in campaigns.items() if k.endswith("-timed")}
    with TemporaryDirectory() as work:
        a, b = (events(root, Path(work), m) for m in ("ids", "http"))
        require(a == b, "different return proofs")
    return dict(queries=timings, events=a, strips=strips(root))


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
