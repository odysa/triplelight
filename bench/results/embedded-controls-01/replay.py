#!/usr/bin/env python3
"""Replay arithmetic from a pinned, redacted panel receipt. No benchmark or answer replay."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

SCHEMA = "control-slots-v1"
# Number of labels and number of distinct RDF triples. Preserve duplicate query labels.
FIXTURES = {
    "bsbm": (3, 9_207_080), "bi11": (3, 101_277_080),
    "watdiv": (1, 4_291_667), "lubm": (3, 9_720_000),
    "bsbm100m": (20, 100_000_748), "bsbm-pc28500": (20, 10_102_032),
    "watdiv-sf100": (20, 10_914_314), "lubm100": (14, 13_409_395),
}
GENERATED = {"bsbm", "bi11", "lubm", "watdiv"}
RUST, PY, OX = "triplelight-rust", "triplelight-python", "pyoxigraph"
TL = "stratified-source"
PEERS = ("oxigraph", "fuseki", "virtuoso")
GUEST = (TL, "qlever-clear", "qlever-replay", *PEERS)
VALID = {"verified", "negative"}
OMITTED = {"invalid", "unissued", "missing"}
CALLS = {"completed", "wrong", "timeout", "oom", "unsupported", "error", "blocked",
         "no_reference", "cache_error"}
STAGES = {"ok", "timeout", "error", "blocked", "unsupported", "oom", "cache_error",
          "format_error", "graph_mismatch"}
METRICS = {"wall_ns", "ready_ns", "build_frame_ns", "rss_bytes", "sampled_rss_bytes",
           "cgroup_peak_bytes", "oom_kills", "store_bytes", "allocated_bytes",
           "sampled_visible_bytes", "sampled_scratch_bytes", "samples"}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(body):
    return hashlib.sha256(body).hexdigest()


def digest(value, width=64):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{" + str(width) + "}", value), "digest")


def number(value, low=0):
    require(type(value) is int and low <= value < 2**63, "integer outside allowed range")


def roster():
    panels = {}
    for suite in FIXTURES:
        arms = (RUST, PY, OX, "duckdb-triples", "duckdb-wide") if suite in GENERATED else (PY, OX)
        panels["embedded-" + suite] = ("embedded", suite, arms)
        panels["container-" + suite + "-all"] = ("container", suite, GUEST)
        for peer in PEERS:
            panels[f"native-{suite}-{peer}"] = ("native", suite, (TL, peer))
    return panels


def slots(track, suite):
    n = 2 * FIXTURES[suite][0]
    return {"first": n, "warm": n} if track == "embedded" else {"first": n, "second": n, "warm": 4*n}


def sensitivity(track, suite):
    if track == "embedded":
        if suite in {"bsbm", "bi11", "lubm"}:
            return "exact_numeric"
        if suite in {"bsbm100m", "bsbm-pc28500"}:
            return "ignore_order"
    return None


def quantiles(times):
    if not times:
        return None
    values = sorted(times)
    return dict(n=len(values), sum_ns=sum(values), **{
        f"p{p}_ns": values[(len(values) * p - 1) // 100] for p in (50, 95, 99)
    })


def paired(left, right, diagnostic=False):
    # Intersect by the frozen (trial, sorted label index, ordinal) position, never by rank.
    tally = Counter()
    times = [], []
    for a, b in zip(left, right, strict=True):
        ok_a, ok_b = (x[2] if diagnostic else x[0] == "completed" for x in (a, b))
        if ok_a and ok_b:
            tally["common"] += 1
            times[0].append(a[1])
            times[1].append(b[1])
        else:
            tally["tl_only" if ok_a else "peer_only" if ok_b else "neither"] += 1
    result = {k: tally[k] for k in ("common", "tl_only", "peer_only", "neither")}
    if not diagnostic:
        result.update(tl=quantiles(times[0]), peer=quantiles(times[1]))
    return dict(requested=len(left), **result)


def check_calls(rows, n, rule, track):
    require(type(rows) is list and len(rows) == n, "incomplete call roster")
    states = {"completed", "wrong", "error", "timeout", "blocked"}
    states.update({"embedded": {"oom", "unsupported", "no_reference"},
                   "container": {"cache_error"}, "native": {"oom"}}[track])
    for row in rows:
        require(type(row) is list and len(row) == 4, "sample shape")
        status, duration, weak, elapsed = row
        require(status in states, "call state")
        if status in {"completed", "wrong", "no_reference"}:
            number(duration, 1)
        elif track == "embedded" and status in {"error", "unsupported"} and duration is not None:
            # A generated worker can emit an answer that then fails validation.
            number(duration, 1)
        else:
            require(duration is None, "untimed verdict has answer time")
        if track != "embedded" and status in {"error", "timeout", "oom", "cache_error"}:
            number(elapsed, 1)
        else:
            require(elapsed is None, "unexpected failure clock")
        if rule and status in {"completed", "wrong"}:
            require(type(weak) is bool and (status == "wrong" or weak), "invalid sensitivity")
        else:
            require(weak is None, "unregistered sensitivity")
    return Counter(s[0] for s in rows)


def lifecycle(track, suite, arm, data):
    expected = {"build": 2}
    if track == "embedded":
        expected = {"worker": 2 * FIXTURES[suite][0]}
        if arm != PY or suite not in GENERATED:
            expected["build"] = 1
    else:
        expected.update({"serve": 2, "client": 2} if track == "container" else {"http": 2})
        if arm == TL:
            expected["verify"] = 2
    require(set(data) == expected.keys(), "wrong lifecycle stages")
    clean = True
    result = {}
    for stage, n in expected.items():
        events = data[stage]
        require(type(events) is list and len(events) == n, "stage count")
        counts = Counter()
        for row in events:
            require(isinstance(row, dict) and set(row) <= METRICS | {"status"}, "unknown metric")
            status = row["status"]
            require(status in STAGES, "stage state")
            counts[status] += 1
            clean &= status == "ok"
            for k in row.keys() - {"status"}:
                number(row[k])
            if status == "blocked":
                require(set(row) == {"status"}, "blocked stage with counters")
            if stage == "build" and status == "ok":
                number(row["store_bytes"], 1)
                number(row["wall_ns"], 1)
            if stage != "build":
                require(not row.keys() & {"store_bytes", "allocated_bytes", "build_frame_ns"}, "build scope")
            if track == "container":
                require(not row.keys() & {"rss_bytes", "sampled_rss_bytes"}, "guest process RSS")
            else:
                require(not row.keys() & {"cgroup_peak_bytes", "oom_kills"}, "native cgroup")
        # Preserve the individual metrics in the receipt. In particular, never sum peaks.
        result[stage] = {"outcomes": counts, "observed": {
            k: {"count": len(vals), "min": min(vals), "max": max(vals)}
            for k in METRICS if (vals := [r[k] for r in events if k in r])
        }}
    return clean, result


def panel(spec, data):
    track, suite, arms = spec
    phases = slots(track, suite)
    n = len(arms) * sum(phases.values())
    state = data["state"]
    counts = Counter(assigned=n, audited=0)
    result = dict(state=state, coverage=counts)
    rule = sensitivity(track, suite)
    if rule:
        result[rule] = Counter(assigned=n, audited=0, strict_completed=0, diagnostic_completed=0,
                               recovered_wrong=0)
    if state in OMITTED:
        require(set(data) == {"state"}, "untrusted measurements")
        counts[state] = n
        return result
    require(state in VALID and set(data) == {"state", "calls", "stages", "source_sha256",
                                            "packet_sha256", "labels_sha256"}, "panel schema")
    for key in ("source_sha256", "packet_sha256", "labels_sha256"):
        digest(data[key])
    require(data["calls"].keys() == phases.keys() and data["stages"].keys() == set(arms), "roster")
    result["labels"], result["distinct_triples"] = FIXTURES[suite]
    result["lifecycle"] = {}
    clean = True
    for arm in arms:
        ok, metrics = lifecycle(track, suite, arm, data["stages"][arm])
        clean &= ok
        result["lifecycle"][arm] = metrics
    bases = 2 if track == "embedded" and suite in GENERATED else 1
    result["phases"] = {}
    for phase, size in phases.items():
        group = data["calls"][phase]
        require(group.keys() == set(arms), "arm inventory")
        outcomes, pairs = {}, []
        for arm in arms:
            rows = group[arm]
            statuses = check_calls(rows, size, rule, track)
            counts.update(statuses)
            outcomes[arm] = dict(outcomes=statuses, strict=quantiles([r[1] for r in rows if r[0]=="completed"]))
            if rule:
                outcomes[arm][rule] = sum(r[2] is True for r in rows)
                result[rule].update(audited=size, strict_completed=statuses["completed"],
                                    diagnostic_completed=outcomes[arm][rule],
                                    recovered_wrong=outcomes[arm][rule] - statuses["completed"])
        for base in arms[:bases]:
            for peer in arms[bases:]:
                row = dict(baseline=base, peer=peer, strict=paired(group[base], group[peer]))
                if rule:
                    row[rule] = paired(group[base], group[peer], diagnostic=True)
                pairs.append(row)
        result["phases"][phase] = dict(arms=outcomes, pairs=pairs)
    counts["audited"] = n
    require(sum(counts[k] for k in CALLS) == n, "outcome total")
    require((counts["completed"] == n and clean) == (state == "verified"), "panel state")
    return result


def summarize(doc):
    require(set(doc) == {"schema", "revision", "producer_sha256", "checker_sha256", "audit_sha256",
                         "artifacts_pinned", "artifact_sha256", "audit_valid", "panels", "smokes"},
            "receipt fields")
    require(doc["schema"] == SCHEMA and type(doc["audit_valid"]) is bool
            and type(doc["artifacts_pinned"]) is bool, "protocol")
    digest(doc["revision"], 40)
    for name in ("producer_sha256", "checker_sha256", "audit_sha256"):
        digest(doc[name])
    binaries = doc["artifact_sha256"]
    require(binaries.keys() <= {"native", "embedded", "wheel", "container"}, "unknown artifact")
    for value in binaries.values():
        digest(value)
    smokes = doc["smokes"]
    require(type(smokes) is list and all(x in OMITTED | {"smoke"} for x in smokes), "smoke state")
    specs = roster()
    panels = doc["panels"]
    require(panels and panels.keys() <= specs.keys(), "unknown or empty scope")
    sources, labels, packets = {}, {}, set()
    report = dict(schema="control-summary-v1", revision=doc["revision"], receipt_sha256=sha(encode(doc)),
                  panels={}, by_suite={}, by_track={}, pooled=Counter(), sensitivity={},
                  smoke_status=Counter(smokes),
                  unscored_smoke_verified_calls=12*smokes.count("smoke"))
    by_track, by_suite = report["by_track"], report["by_suite"]
    for name, data in panels.items():
        track, suite, _ = specs[name]
        row = report["panels"][name] = panel(specs[name], data)
        for group in (by_track.setdefault(track, Counter()), by_suite.setdefault(suite, Counter()), report["pooled"]):
            group.update(row["coverage"])
        rule = sensitivity(track, suite)
        if rule:
            report["sensitivity"].setdefault(rule, Counter()).update(row[rule])
        if data["state"] in VALID:
            require(sources.setdefault(suite, data["source_sha256"]) == data["source_sha256"] and
                    labels.setdefault(suite, data["labels_sha256"]) == data["labels_sha256"], "fixture changed")
            require(data["packet_sha256"] not in packets, "repeated packet")
            packets.add(data["packet_sha256"])
    report["out_of_scope"] = sorted(specs.keys() - panels.keys())
    total = report["pooled"]
    require(total["assigned"] == total["audited"] + sum(total[k] for k in OMITTED), "denominator")
    if doc["audit_valid"]:
        require(total["assigned"] == total["audited"] and all(x == "smoke" for x in smokes)
                and bool(smokes) == ("container" in by_track), "audit scope")
        needed = set(by_track)
        if "embedded" in by_track:
            needed.update({"native", "wheel"})
        require(needed <= binaries.keys(), "missing release digests")
    report["all_strict"] = doc["audit_valid"] and all(p["state"] == "verified" for p in panels.values())
    report["artifacts_pinned"] = doc["artifacts_pinned"]
    report["audit_valid"] = doc["audit_valid"]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    raw = args.receipt.read_bytes()
    require(sha(raw) == args.sha256, "receipt SHA-256")
    doc = json.loads(raw)
    require(encode(doc) == raw, "noncanonical or duplicate JSON fields")
    summary = encode(summarize(doc))
    if args.check:
        require(args.check.read_bytes() == summary, "summary drift")
    else:
        print(summary.decode(), end="")


if __name__ == "__main__":
    main()
