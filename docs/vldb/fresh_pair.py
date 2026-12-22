"""Replay a single-build, same-boot WDBench comparison on the two query interfaces."""

import argparse
import json
from pathlib import Path

from . import full_logs, rescore, rescore_full

import corpus
from corpus_pack import digest, encoded, pinned, require

ROOT = rescore.RESULTS / "crj-fresh1"
REFERENCE = rescore.RESULTS / "wdbench-hdt-tail/answers.json"
EARLIER = rescore.RESULTS / "crj-corpus/summary.json"
EARLIER_SHA = "0a6b3166f0e691b6ba06a88d427ccbc7ca7e1aaae7f5a4809f7dd851789eb7d6"
BOOT = "5f8f99156a64dbd325bf92fda6a40fe5be5bb8183f72540fdd2a01ba454e3bf0"
BUILD = {
    "source": "ed33705aefcbf06dd5332fd5cf146186be2130e9",
    "package_sha256": "3b0b9170e7f1171c122af6ed772ec79cb8fc2e20032a4e11ae8bf0eb638fe369",
    "workers": {
        "http": "a279713b766cec460db2916b311c9ad49a9146fbdfd17df57fae7f8bf3062715",
        "ids": "097d804d84075032961628bb85617362c4f1a9a9c4fe121bbb9f123320365e90",
    },
}
GATES = ("gate-fresh1-both-base", "gate-fresh1-both-integrated")
SWEEPS = (
    "full-fresh1-ids-base",
    "full-fresh1-ids-integrated",
    "full-fresh1-http-integrated",
    "full-fresh1-http-base",
)
SEQUENCE = GATES + SWEEPS
RECEIPTS = {
    "full-fresh1-http-base": "3d70f1b58885d5d83d735b2dea079e188aee1ccfdc1abaade38b463be80be713",
    "full-fresh1-http-integrated": "74619af6d1bd835fc0a0ef269e75f63f36dbaa37850cac85671439b4415aeebf",
    "full-fresh1-ids-base": "06e75a8465230608612d30e97c2dd04595c369de2867866d158c6f8878f22d63",
    "full-fresh1-ids-integrated": "87ebca04984474776483b17033fe47e09f4dcafe2619c701682dc9c2c50a892a",
    "gate-fresh1-both-base": "5f67400d03dfaa2480bc2070302761f1ae3a34633bb848a952cb141023d31b80",
    "gate-fresh1-both-integrated": "68778b5d9ccc2d985358ef5239d90d9283cd98364c19f0a0c5657cf85d4d1b5e",
}


def publish(input_dir, root):
    """Bind the transferred data and worker package before exporting public receipts."""
    root.mkdir(exist_ok=True)
    for tag in SEQUENCE:
        run = full_logs.crj.pack(input_dir, tag, installation=full_logs.local_install)
        full_logs.crj.publish(root, tag, run)


def schedule(runs):
    require(
        runs.keys() == set(SEQUENCE),
        "expected both gates and all four interface trials",
    )
    previous = 0
    samples = set()
    for tag in SEQUENCE:
        run = runs[tag]
        require(
            run["tag"] == tag
            and run["boot_sha256"] == BOOT
            and run["kernel"] == "7.0.0-1021-gcp",
            "different execution environment",
        )
        require(run["build"] == BUILD, "different deployment")
        times = run["utc_seconds"]
        require(times["started"] >= previous, "order or overlap")
        previous = times["complete"]
        samples.add(run["evidence"]["inputs_sha256"]["samples.jsonl"])
    require(len(samples) == len(runs), "repeated samples")


def partition(a, b, mode, group):
    """Keep every changed clock accessible, including subthreshold losses."""
    left, right = [run["evidence"]["modes"][mode]["outcomes"] for run in (a, b)]
    ca, cb = [run["clocks"][mode] for run in (a, b)]
    shared = [k for k in group if isinstance(left[k], list) and left[k] == right[k]]
    delta = {k: cb[k][1] - ca[k][1] for k in shared}
    exposure = {k: cb[k][0] - ca[k][0] for k in group}

    def changes(cost):
        return dict(
            net_ns=sum(cost.values()),
            slower=corpus.distribution(n for n in cost.values() if n > 0),
            faster=corpus.distribution(-n for n in cost.values() if n < 0),
            tied=sum(n == 0 for n in cost.values()),
        )

    return dict(
        assigned=changes(exposure),
        matched=changes(delta),
        matched_delta_sha256=digest(encoded(delta)),
        all_delta_sha256=digest(encoded(exposure)),
    )


def comparisons(runs, historical):
    pairs = {}
    cross = {}
    for mode in ("ids", "http"):
        base, trial = [runs[f"full-fresh1-{mode}-{p}"] for p in ("base", "integrated")]
        keys = list(base["clocks"][mode])
        require(
            keys == list(trial["clocks"][mode]) and len(keys) == 2658, "attempt order"
        )
        groups = {
            "all": keys,
            "earlier_active": historical,
            "remainder": [k for k in keys if k not in historical],
        }
        matched = corpus.compare(base, trial, historical)
        pairs[mode] = dict(
            matched=matched,
            clock_changes={
                name: partition(base, trial, mode, q) for name, q in groups.items()
            },
        )
    for policy in ("base", "integrated"):
        ids, http = [
            runs[f"full-fresh1-{mode}-{policy}"]["evidence"]["modes"][mode]["outcomes"]
            for mode in ("ids", "http")
        ]
        require(list(ids) == list(http), "interface order")
        cross[policy] = corpus.audit.join(ids, http, ids.keys())
    return pairs, cross


def report(root):
    runs, digests = corpus.load(root)
    require(digests == RECEIPTS, "wrong full-run or gate receipts")
    schedule(runs)
    refs, pins = corpus.reference_sets(None)
    gate = refs["gate_jena"]
    gates = {
        tag: {
            m: corpus.audit.join(gate, worker["outcomes"], gate.keys())
            for m, worker in runs[tag]["evidence"]["modes"].items()
        }
        for tag in GATES
    }
    historical = pinned(EARLIER, EARLIER_SHA)["observation"]["active"]
    require(len(set(historical)) == len(historical) == 10, "earlier observer")
    lookup, anchors = rescore_full.references(REFERENCE)
    ordinary = {name: value for name, (_, value) in lookup.items()}
    scores = rescore_full.report(root, False, REFERENCE)["logs"]
    require(set(scores) == set(SWEEPS), "incomplete independent replay")

    summaries = {
        name: corpus.summarize(runs[name], historical, {"independent": ordinary})
        for name in SWEEPS
    }
    for name, r in summaries.items():
        scored = scores[name]
        require(
            r["all"]["complete"] == scored["typed"]["queries"]
            and r["all"]["rows"] == scored["typed"]["rows"]
            and r["all"]["attempt_wall"]["sum_ns"] == scored["assigned_wall_ns"]
            and r["all"]["selected"] == scored["attempts"] == 2658
            and r["all"]["statuses"]
            == dict(scored["incomplete"], ok=scored["typed"]["queries"])
            and all(
                r["all"]["typed_clock"][key + "_ns"] == ns
                for key, ns in scored["typed"]["clock_ns"].items()
            ),
            "cross-check",
        )
    pairs, cross = comparisons(runs, historical)
    return dict(
        format="crj-fresh-pairs-v1",
        boot_sha256=BOOT,
        build=BUILD,
        sequence=SEQUENCE,
        digests=digests,
        historical=dict(source=EARLIER_SHA, active=historical),
        anchors=anchors,
        gate_sources=pins,
        gates=gates,
        full=summaries,
        validation=scores,
        paired=pairs,
        ids_vs_http=cross,
        disagreements=corpus.discrepancies(runs, {"independent": ordinary}),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument(
        "--capture",
        type=Path,
        help="private WD1 directory containing all six verified receipts",
    )
    args = parser.parse_args()
    if args.capture:
        publish(args.capture, args.root)
    else:
        print(json.dumps(report(args.root), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
