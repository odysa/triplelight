"""Compare direct and grouped witness coverage on a fixed worker, copy and schedule."""

import argparse
from pathlib import Path

import contact_demo as demo
from contact_demo import require
import contact_memory as baseline
from contact_mixed_model import PLANS
import contact_rent_edges as degrees
from contact_rent_yago import archive, read
import contact_yago as study

SOURCE = "697161c99190a53fdffb76368cc56731a2d75eb4"
TREE = "66c1fd359b0315d1429b7de8acdafa60bd9dce34"
ARMS = tuple("contact-" + x for x in PLANS)
PANEL = study.Panel((SOURCE, TREE), ARMS, frozenset())
PRIOR = baseline.ORIGINAL.parent / "memory"


def witness(d, n):
    """Global credits subsume a subset of the native future-credit partition."""
    policy = d["contact_policy"]
    if "contact-" + policy not in demo.SUFFIX:
        require("saturation_opened" not in d, "unexpected group receipts")
        return
    require(d["saturation_labels"] <= d["edges"] + n, "duplicate group skip")
    require(d["saturation_expired"] <= d["saturation_hits"], "expiry without direct credit")
    require(d["saturation_prepaid"] <= d["contact_future_pairs"], "unpaid suffix")
    if policy == "points":
        require(not d["saturation_labels"], "group hit in direct ablation")
    if policy == "labels":
        require(not d["saturation_hits"], "direct hit in group ablation")
    if d["saturation_declined"]:
        require(not d["saturation_opened"], "proof installed after denial")


def contract(data, old):
    refs = {}
    for r in old["rows"]:
        if r["status"] == "ok" and r["factor_path"]:
            refs[r["name"], r["sweep"], r["plan"]] = r["dispatch_path"][0]
    cap = data["meta"]["memory_mb"]
    for r in data["rows"]:
        for d in r["dispatch_path"]:
            if d.get("contact_policy"):
                baseline.accounting(d, cap)
                witness(d, min(d["sources"], d["targets"]))
        if r["status"] != "ok" or not r["factor_path"]:
            continue
        (d,), (f,) = r["dispatch_path"], r["factor_path"]
        base = refs[r["name"], r["sweep"], "contact-trim"]
        require(d["paid_sha256"] == base["paid_sha256"], "different purchased prefix")
        require(all(d[k] == base[k] for k in baseline.PROOFS), "changed reservation schedule")
        require(d["pairs"] <= base["pairs"], "extra explicit visit")
        m, n = sorted([f["sources"], f["targets"]], reverse=True)
        require(d["window_bytes"] == 8 * m, "changed opening charge")
        if r["plan"] in ARMS[:2]:
            prior = refs[r["name"], r["sweep"], r["plan"]]
            for k in ("pairs", "demand_sha256", "peak_bytes", "contact_closed_columns"):
                require(d[k] == prior[k], f"old arm changed {k}")
        if d["contact_policy"] == "trim":
            continue
        live = d["contact_index_bytes"] and not d["saturation_declined"]
        require(d["saturation_bytes"] == (4 * n if live else 0), "wrong cursor allocation")
        require(
            d["contact_closed_columns"] == base["contact_closed_columns"] + d["saturation_columns"],
            "different retirement partition",
        )
        if r["plan"] in demo.SUFFIX and live:
            require(d["saturation_opened"] == d["window_resumed"], "uncredited active row")


def verify_inputs(data, cap, panel):
    meta = data["meta"]
    if cap is None:
        old = read(PRIOR / "classes.json.gz")
        counts = study.verify(data, panel)
    else:
        old = read(PRIOR / "degree-128.json.gz")
        require(
            (meta["memory_mb"], meta["cache_mb"], meta["timeout_s"]) == (cap, 32, study.DEADLINE),
            "wrong limit",
        )
        require("first" not in meta and cap in baseline.CAPS, "wrong structural selection")
        expected = dict(
            old["meta"],
            source=panel.pin[0],
            tree=panel.pin[1],
            binaries=meta["binaries"],
            compiler=meta["compiler"],
        )
        counts = degrees.verify_against(data, panel, expected)
        baseline.verify_workers(data, cap, panel)
    require(meta["db"] == old["meta"]["db"], "different compact store")
    return counts, old


def verify(data, cap):
    counts, old = verify_inputs(data, cap, PANEL)
    contract(data, old)
    return counts


def run(panel, check, title):
    parser = argparse.ArgumentParser(description=title)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--release", type=Path)
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--stage", choices=("classes", "128", "64"))
    args = parser.parse_args()
    root = args.directory.resolve()
    for key, limit in [("classes", None), *(("degree-" + str(n), n) for n in baseline.CAPS)]:
        if args.stage and args.stage != (str(limit) if limit else "classes"):
            continue
        path = root / (key + ".json.gz")
        if args.stage:
            require(args.release and args.inputs, "need worker and database")
            release, base = args.release.resolve(), args.inputs.resolve()
            if limit is None:
                study.capture(release, base, root / key, panel)
                data = study.packed(root / key)
            else:
                baseline.capture(release, base, root / key, limit, panel=panel)
                data = baseline.packed(root / key, panel=panel)
            archive(data, path)
        print(key, check(read(path), limit))


if __name__ == "__main__":
    run(PANEL, verify, __doc__)
