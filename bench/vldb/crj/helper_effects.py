"""Replay the mixed frontier and helper experiments without disclosing graph IDs."""
import argparse
from collections import Counter, defaultdict
import json
from math import exp, fsum, log
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from check_trials import inspect
from replay_campaign import check_fixture, check_logs, check_controls, fixture, unpack
from trials import checksum, require


TIMED = ("held", "residuals", "assistance")
INTERVAL = {"assist-meeting": 1, "assist-quarter": 4, "guarded": 1, "guarded4": 4, "guarded16": 16}
ARMS = ("main", "disabled", "meeting", "relay-meeting", "frontier4", "frontier16", *INTERVAL)
WORK = ("events", "edges", "rounds", "exposures", "assisted", "sealed", "relayed")
KEYS = ("eligible", "reason", "rows", "pairs", "plus", "inverse", "predicate_known", "counts")
# Divide the first latency by the second. A ratio above one favors
# the second arm. Include same-build controls.
PAIRS = (("main", "disabled"), ("main", "guarded"), ("disabled", "meeting"),
         *(("meeting", a) for a in ARMS[3:]),
         ("relay-meeting", "frontier4"), ("frontier4", "frontier16"),
         ("frontier4", "guarded"), ("assist-meeting", "guarded"),
         ("assist-quarter", "guarded4"), ("guarded", "guarded4"), ("guarded4", "guarded16"))


def verify(batch, control, case):
    """A helper has one timer per role. Exposures do not reset at each pivot."""
    arm = batch["strategy"]
    require(not batch["fallback"] and batch["eligible"] == case["eligible"], "dispatch drift")
    require(all(batch[k] == control[k] for k in KEYS), "changed logical request")
    if not batch["eligible"]:
        require(batch["reason"] in ("same", "fixed") and not batch["events"], "unsupported work")
        return
    require(all(control[k] == case[k] for k in ("rows", "pairs", "sources", "targets", "plus",
                                               "inverse", "predicate_known")), "input shape")
    touched = 0
    for key in ("sources", "targets"):
        extra = batch[key] - control[key]
        require(0 <= extra <= (control[key] if arm in INTERVAL else 0), "auxiliary root count")
        touched += extra
    work = {k: batch.get(k, 0) for k in WORK}
    require(all(type(v) is int and v >= 0 for v in work.values()), "invalid counters")
    require(batch["input_bytes"] + batch["scratch_bytes"] == batch["peak_bytes"], "memory drift")
    require(work["edges"] <= work["events"] == batch["seeks"] == 2 * work["rounds"] + work["assisted"],
            "event accounting")
    require(work["sealed"] + work["relayed"] <= batch["pairs"], "too many certificates")
    if arm in INTERVAL:
        spacing = INTERVAL[arm]
        # At most one first non-seed neighbor per principal. A helper's
        # unspent residue lies in [0,spacing-1] even if it becomes a principal.
        pending = batch["exposures"] - spacing * batch["assisted"]
        require(0 <= pending <= (spacing - 1) * (control["sources"] + control["targets"])
                and touched <= batch["exposures"] <= 2 * batch["rounds"], "helper credit")
    else:
        require("assisted" not in batch and "exposures" not in batch, "unexpected helper")
    if arm.startswith("assist-"):
        require(work["sealed"] == 0, "unguarded sealing")


def score(records, reference):
    cases = {c["id"]: c for c in reference["cases"]}
    batches, totals = {}, {}
    for arm in ARMS:
        samples = records[arm]
        require(all(r["status"] == "ok" for r in samples), "diagnostic failure")
        if arm in ("main", "disabled"):
            require(all(not r["batches"] for r in samples), "baseline emitted counters")
            continue
        seen = batches[arm] = {}
        total = totals[arm] = Counter()
        for row in samples:
            key = row["id"]
            (b,) = row["batches"]
            require(b["strategy"] == arm, "strategy changed")
            seen[key] = {k: v for k, v in b.items() if not k.endswith("_ns")}
            base = batches["meeting"][key]
            verify(b, base, cases[key])
            total[b["reason"]] += 1
            total.update({k: b.get(k, 0) for k in WORK})
            total["auxiliary_roles"] += b["sources"] + b["targets"] - base["sources"] - base["targets"]
            total["max_peak_bytes"] = max(total["max_peak_bytes"], b["peak_bytes"])
    return batches, totals


def changes(values):
    return dict(delta=sum(values.values()), less=sum(v < 0 for v in values.values()),
                equal=sum(v == 0 for v in values.values()), more=sum(v > 0 for v in values.values()),
                nonzero={k: v for k, v in values.items() if v})


def effects(batches):
    """Compare a combination with the better standalone event count on each query."""
    result = {}
    for arm, records in batches.items():
        if arm == "meeting":
            continue
        trials = {"meeting": ("meeting",)}
        if arm in ("guarded", "guarded4"):
            active = "assist-meeting" if arm == "guarded" else "assist-quarter"
            trials["best_single"] = ("frontier4", active)
        result[arm] = {
            key: changes({q: row["events"] - min(batches[x][q]["events"] for x in baseline)
                          for q, row in records.items()})
            for key, baseline in trials.items()
        }
    return result


def ratio(values):
    return round(exp(fsum(log(v) for v in values) / len(values)), 6)


def timings(samples, mode):
    """Equal query and block weights. Warmups must still be correct."""
    work = defaultdict(lambda: defaultdict(list))
    for s in samples:
        require(s["status"] == "ok", "timed failure")
        if s["repeat"] >= 0:
            work[s["id"]][s["block"]].append(s[mode + "_ns"])
    require(all(set(rows) == {0, 1} and all(len(v) == 6 and min(v) > 0 for v in rows.values())
                for rows in work.values()), "unbalanced blocks")
    return {q: [median(blocks[b]) for b in range(2)] for q, blocks in work.items()}


def paired(left, right):
    require(left.keys() == right.keys() and left, "different case sets")
    speedups = {k: median(t) / median(right[k]) for k, t in left.items()}
    blocks = [ratio([v[b] / right[k][b] for k, v in left.items()]) for b in range(2)]
    return dict(speedup=ratio(list(speedups.values())), blocks=blocks,
                wins=sum(v > 1 for v in speedups.values()), ties=sum(v == 1 for v in speedups.values()),
                slower={k: round(v, 8) for k, v in speedups.items() if v < 1})


def review(root, tmp):
    meta = json.loads((root / "provenance.json").read_bytes())
    spec = json.loads((root / "campaign.json").read_bytes())
    require(checksum(root / "campaign.json") == meta["campaign"]["manifest"], "campaign drift")
    require(set(spec["fixtures"]) == {"tiny", "train", *TIMED}, "wrong suites")
    output, common, receipts = {}, {}, {}
    counts = Counter()
    for name, trial in spec["fixtures"].items():
        phases = ["diagnostic", "timed"] if name in TIMED else ["diagnostic"]
        require(trial == dict(split=name, arms=list(ARMS), phases=phases), "protocol drift")
        directory = tmp / name
        reference = fixture(directory, trial)
        report = output[name] = {}
        diagnostic = None
        for mode in ("ids", "http"):
            for phase in phases:
                key = f"{name}-{mode}-{phase}"
                panel = tmp / key
                unpack(root / key, panel)
                receipts[key] = checksum(panel / "complete.json")
                run, rows = inspect(panel)
                check_controls(common, name, phase, run)
                check_fixture(run, rows, reference, checksum(directory / "manifest.json"))
                timed = phase == "timed"
                require(run["mode"] == mode and run["binaries"] == spec["binaries"][mode]
                        and run["boot_sha256"] == meta["campaign"]["boot_sha256"]
                        and run["threads"] == 4 and run["timeout_s"] == 10
                        and run["memory_mib"] == 256 and run["cache_mib"] == 128
                        and run["diagnostics"] != timed and tuple(rows) == ARMS
                        and (run["runs"], run["warmups"]) == ((3, 1) if timed else (1, 0)),
                        "changed campaign controls")
                for group in rows.values():
                    counts.update("diagnostic" if not timed else "warmup" if s["repeat"] < 0 else "measured"
                                  for s in group)
                if timed:
                    times = {a: timings(samples, mode) for a, samples in rows.items()}
                    report[mode] = {f"{a}/{b}": paired(times[a], times[b]) for a, b in PAIRS}
                    continue
                check_logs(panel, rows)
                batches, totals = score(rows, reference)
                if diagnostic is None:
                    diagnostic = batches
                    report["work"] = totals
                    report["event_deltas"] = effects(batches)
                require(batches == diagnostic, "physical work differed between interfaces")
    require(receipts == meta["trials"], "unrecognized trial receipt")
    return dict(counts=counts, panels=output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    with TemporaryDirectory() as folder:
        print(json.dumps(review(parser.parse_args().root, Path(folder)), indent=2))
