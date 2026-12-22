"""Replay WDBench under ID, owned-term and HTTP result contracts."""

from collections import Counter
import json
import math
from itertools import combinations, product
from pathlib import Path

from . import fresh_pair as before, full_logs, rescore_full

from audit_pack import encoded, require
from prepare import digest
import owned_audit
import owned_report

ROOT = Path(__file__).resolve().parents[2] / "bench/results/wd-owned1"
OWNED = {
    "base": "77e6e23c48c41a0f39b59f2283e77a4f43f1c1beecafb44152f2adbeef45a921",
    "integrated": "7a198bdab29200e05fbb75ac0dfd4dc8ad05bea2d19a5a824fd49e96dd56cb25",
}
MODES = ("ids", "http", "owned")
ARMS = ("base", "integrated")
BOOT_FILE = "22f265cc1622e4c37de545e5341ba6eb61931326921eefaabd077b8259a33984"


def complete(row):
    return isinstance(row.outcome, list)


def status(row):
    return "ok" if complete(row) else row.outcome


def summarize(group, clock):
    """Pair only the same queries. Keep raw exchange clocks separate."""
    if not group:
        return dict(n=0)
    a, b = ([getattr(pair[i], clock) for pair in group.values()] for i in (0, 1))
    require(min(a) > 0 and min(b) > 0, "nonpositive timing")
    logs = [math.log(x / y) for x, y in zip(a, b, strict=True)]
    total = math.fsum(logs)
    n = len(a)
    ratios = (
        [round(math.exp((total - drop) / (n - 1)), 8) for drop in logs] if n > 1 else []
    )
    return dict(
        n=n,
        cases_sha256=digest(encoded(list(group))),
        base=before.corpus.distribution(a),
        integrated=before.corpus.distribution(b),
        geometric=round(math.exp(total / n), 8),
        omit_one=[min(ratios), max(ratios)] if ratios else None,
        slower=sum(x < 0 for x in logs),
        faster=sum(x > 0 for x in logs),
        tied=logs.count(0),
    )


def intersection(jobs, refs):
    """A comparison requires the independently checked bag at every member."""
    members = list(jobs)
    keys = list(members[0])
    require(all(list(j) == keys for j in members), "unbalanced schedules")
    return {
        k
        for k in keys
        if k in refs and all(j[k].outcome == refs[k][1] for j in members)
    }


def transitions(left, right):
    require(list(left) == list(right), "different order")
    counts, changes, conflicts = Counter(), {}, []
    for k, a in left.items():
        b = right[k]
        pair = f"{status(a)}->{status(b)}"
        counts[pair] += 1
        if status(a) != status(b):
            changes[k] = pair
        elif complete(a) and a.outcome != b.outcome:
            conflicts.append(k)
    return dict(transitions=counts, changes=changes, unequal_bags=conflicts)


def paired(a, b, refs, active, aligned):
    matched = intersection([a, b], refs)
    groups = dict(
        all=set(a), earlier_active=set(active), remainder=set(a) - set(active)
    )
    report = {}
    for name, keys in groups.items():
        pairs = {k: (x, b[k]) for k, x in a.items() if k in keys}
        shared = {k: v for k, v in pairs.items() if k in matched}
        fixed = {k: v for k, v in shared.items() if k in aligned}
        report[name] = dict(
            assigned_wall=summarize(pairs, "wall_ns"),
            matched_wall=summarize(shared, "wall_ns"),
            matched=summarize(shared, "clock_ns"),
            all_six=summarize(fixed, "clock_ns"),
        )
    return dict(**transitions(a, b), groups=report)


def reads(jobs, rows, refs, active):
    matched = intersection(rows, refs)
    groups = {}
    for arm, job in jobs.items():
        groups[arm] = {}
        for sample in job["samples"]:
            counter = sample["cgroup"]
            observed = [counter[k + "_delta"] for k in ("read_bytes", "pgmajfault")]
            groups[arm][sample["case"]] = (
                "unknown" if None in observed else "io" if any(observed) else "zero"
            )
    a, b = rows
    partition = {}
    for k in a:
        if k not in matched:
            continue
        label = groups["base"][k] + "->" + groups["integrated"][k]
        partition.setdefault(label, {})[k] = (a[k], b[k])
    return {
        name: dict(
            all=summarize(group, "clock_ns"),
            remainder=summarize(
                {k: v for k, v in group.items() if k not in active}, "clock_ns"
            ),
        )
        for name, group in partition.items()
    }


def schedule(jobs, past):
    """Verify deployment, graph, output limits and chronology across protocols."""
    end = past[before.SWEEPS[-1]]["utc_seconds"]["complete"] * 10**9
    e = past[before.SWEEPS[0]]["evidence"]
    for arm in ARMS:
        m = jobs[arm]["manifest"]
        require(
            m["boot_sha256"] == BOOT_FILE
            and m["revision"] == before.BUILD["source"]
            and m["kernel"] == past[before.SWEEPS[-1]]["kernel"]
            and m["started_ns"] >= end
            and m["policy"] == arm
            and m["mode"] == "owned"
            and m["suite"] == "full",
            "unexpected owned job",
        )
        g = m["graph"]
        require(
            m["store"] == e["base_sha256"]
            and g["graph_variant"] == e["graph"]
            and g["source_hdt_sha256"] == e["hdt_sha256"]
            and g["mapping_sha256"] == e["mapping_sha256"],
            "unmatched graph or store",
        )
        require(
            all(m["limits"][k.removesuffix("_s")] == v for k, v in e["limits"].items()),
            "different cap",
        )
        end = jobs[arm]["complete"]["ended_ns"]


def report():
    old, pins = before.corpus.load(before.ROOT)
    require(pins == before.RECEIPTS, "previous release drift")
    before.schedule(old)
    jobs = {}
    for arm, pin in OWNED.items():
        path = ROOT / f"owned1-full-owned-{arm}.json.gz"
        require(digest(path.read_bytes()) == pin, "changed transfer")
        jobs[arm] = owned_audit.load(path)
    schedule(jobs, old)
    raw = owned_report.analyze(jobs.values())
    require(
        (ROOT / "report.json").read_bytes() == encoded(raw), "changed owned results"
    )
    active = before.pinned(before.EARLIER, before.EARLIER_SHA)["observation"]["active"]
    lookup, reference = rescore_full.references(before.REFERENCE)
    trials = {}
    rescored = {}
    for directory in (before.ROOT, ROOT):
        for tag, info, samples in full_logs.runs(directory, False):
            key = info["mode"], info["policy"]
            require(
                key not in trials and info["revision"] == before.BUILD["source"],
                "duplicate job or source drift",
            )
            trials[key] = {s.case: s for s in samples}
            rescored[tag] = rescore_full.score(samples, lookup, reference)
    require(set(trials) == set(product(MODES, ARMS)), "incomplete interface coverage")
    all_six = intersection(trials.values(), lookup)
    pairs = {}
    for mode in MODES:
        a, b = [trials[mode, arm] for arm in ARMS]
        pairs[mode] = paired(a, b, lookup, active, all_six)
    io = reads(jobs, [trials["owned", arm] for arm in ARMS], lookup, active)
    compare = {
        f"{x}-{y}/{p}": transitions(trials[x, p], trials[y, p])
        for x, y in combinations(MODES, 2)
        for p in ARMS
    }
    return dict(
        format="wdbench-three-results-v1",
        source=before.BUILD["source"],
        owned=OWNED,
        earlier=pins,
        boot_by_protocol=dict(owned=BOOT_FILE, crj=before.BOOT),
        references=reference,
        scores=rescored,
        earlier_active=active,
        policies=pairs,
        between_interfaces=compare,
        all_six=len(all_six),
        owned_io=io,
    )


def clean(results):
    return all(
        not r["mismatches"]
        and not r["no_reference"]
        and not r["count_only"]["disagree"]
        and not r["incomplete"].get("invalid_answer")
        for r in results["scores"].values()
    ) and all(
        not r["unequal_bags"]
        for key in ("policies", "between_interfaces")
        for r in results[key].values()
    )


if __name__ == "__main__":
    result = report()
    print(json.dumps(result, sort_keys=True, indent=2))
    raise SystemExit(0 if clean(result) else 1)
