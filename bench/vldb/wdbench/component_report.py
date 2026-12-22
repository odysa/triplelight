"""Verify complete component sessions and derive a pooled public receipt."""

from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
import re

from component_driver import METRICS
from component_plan import (
    BYTES,
    CAP,
    LIMITS,
    RESULTS,
    STORE,
    digest,
    encoded,
    fixtures,
    registration,
    require,
    stamp,
    tickets,
)

DECISIONS = {
    "none",
    "empty",
    "witness",
    "unknown_term",
    "vertex_limit",
    "work_limit",
    "workspace",
    "aborted",
}
STATES = {
    "ok",
    "memory_limit",
    "timeout",
    "cancelled",
    "unsupported",
    "storage_error",
    "graph_error",
    "syntax",
    "oversized_rows",
    "oversized_bytes",
    "unexpected_result",
}
NO_FRAME = {
    "startup_error",
    "client_timeout",
    "protocol_error",
    "disk_guard",
    "deadline_guard",
    "after_startup_error",
}
COMPLETE = {"empty", "witness"}
TOTALS = (
    "work",
    "lookups",
    "closure",
    "leading",
    "spoke",
    "counts",
    "probes",
    "initialization",
    "admitted",
    "unwound",
    "materialized",
    "refusals",
    "refused",
    "flat",
    "spill",
)
PEAKS = ("vertices", "frontier", "peak")


def hexadecimal(value, n):
    return type(value) is str and len(value) == n and bool(re.fullmatch("[0-9a-f]+", value))


def number(value):
    return type(value) is int and 0 <= value < 2**64


def typed_fixture(f):
    # Match the wire protocol's typed canonicalization independently.
    # Sort columns as leaf, x, z. Include the row once per intermediate.
    answer = f.answer()
    result = sha256(b'["leaf", "x", "z"]')

    def tagged(label):
        return {"type": "uri", "value": "urn:" + label}

    rows = [encoded([tagged(leaf), tagged(center), tagged(z)]) for center, leaf, z in answer]
    for row in sorted(rows):
        result.update(b"\n" + row)
    return [len(answer), result.hexdigest()]


def inspect(row, arm):
    """Distinguish malformed receipts from actual execution violations."""
    issues = []

    def check(ok, kind):
        if not ok:
            issues.append(kind)

    state = row["status"]
    require(state in STATES | NO_FRAME, "unknown worker outcome")
    if state in NO_FRAME:
        require("metrics" not in row and "typed" not in row, "stray worker data")
        return issues
    m = row["metrics"]
    decision = row["decision"]
    require(decision in DECISIONS, "unrecognized decision")
    require(set(m) == set(METRICS) and all(map(number, m.values())), "counter format")
    require(number(row["size"]) and number(row["rows"]), "size format")
    check(row["size"] <= BYTES and (state == "ok") == bool(row["size"]), "body cap")
    check(state != "ok" or row["rows"] <= CAP, "row cap")
    if state == "ok":
        check(row["validation"] in {"ok", "unsupported_bnode"}, "malformed answer")
        if row["validation"] == "ok":
            typed = row["typed"]
            require(type(typed) is list and len(typed) == 2 and hexadecimal(typed[1], 64), "digest format")
            check(typed[0] == row["rows"], "typed rows")
        else:
            check(row["typed"] is None, "unverified typed payload")
    else:
        check(row["validation"] == "no_body" and row["typed"] is None, "partial payload")
    check(
        not any(m[k] for k in ("reserved", "spill", "live", "aborted_spill", "cleanup", "saturated")),
        "nonspilling ledger",
    )
    check(m["peak"] <= BYTES and max(m["peak"], m["unwound"]) <= m["admitted"], "query quota")
    check(m["frontier"] <= m["peak"] and m["frontier"] % 24 == 0, "frontier ledger")
    check(m["work"] == sum(m[k] for k in METRICS[3:10]), "unbalanced meter")
    if decision == "none":
        check(not any(m[k] for k in METRICS[:10]), "inactive observations")
    else:
        check(arm != "off", "disabled activation")
        if arm != "off":
            vertices, work = LIMITS[arm]
            check(m["vertices"] <= vertices and m["work"] <= work, "work or vertex quota")
            check(m["frontier"] <= 24 * (vertices - 1), "frontier quota")
            check(decision != "vertex_limit" or m["vertices"] == vertices, "vertex stop")
            check(decision != "work_limit" or m["work"] == work, "work stop")
        if decision in COMPLETE:
            v = m["vertices"] - 1
            check(
                v >= 0 and 24 * v <= m["frontier"] <= 24 * (max(8, 2 * v - 2) if v else 0),
                "completed frontier",
            )
        if decision == "empty":
            check(row["rows"] == 0 and m["materialized"] == 0, "empty certificate")
        if decision == "aborted":
            check(state in {"storage_error", "timeout", "cancelled", "graph_error"}, "aborted status")
    check(arm != "scalar" or m["spoke"] == 0, "unexpected synchronized seek")
    return issues


def frames(raw, source):
    definitions = list(fixtures()) if not source else None
    n = len(source) if source else len(definitions)
    observed = defaultdict(set)
    rows = raw["samples"]
    groups = defaultdict(list)
    errors = Counter()
    for row, ticket in zip(rows, tickets(n, 1 if source else 2), strict=True):
        _, i, mode, arm = ticket
        require(row["ticket"] == list(ticket), "ticket missing or reordered")
        errors.update(inspect(row, arm))
        answer = row.get("typed")
        if source:
            case, cohort, before = source[i]
            require(hexadecimal(row["opening"], 64), "missing opening")
            require(row["query"] == digest(case.query) and row["cohort"] == cohort, "changed selection")
            prior = [v for v in before if isinstance(v, list)]
            if answer and prior and any(v != answer for v in prior):
                errors["previous typed disagreement"] += 1
            if cohort == "index_over" and (answer or row.get("decision") == "empty"):
                errors["conflicting over-cap proof"] += 1
        else:
            f = definitions[i]
            require(
                row["query"] == digest(f.text()) and row["cohort"] == f.label, "changed synthetic ticket"
            )
            expected = typed_fixture(f)
            if row["status"] == "ok" and answer != expected:
                errors["synthetic typed mismatch"] += 1
            if row.get("decision") in COMPLETE:
                if (row["decision"] == "witness") != bool(expected[0]):
                    errors["synthetic gate mismatch"] += 1
        if answer:
            observed[i].add(tuple(answer))
        groups[(row["cohort"], mode, arm)].append(row)
    errors["cross-arm bag disagreement"] += sum(len(s) > 1 for s in observed.values())
    return groups, errors


def totals(group, private):
    valid = [r for r in group if "metrics" in r]

    def measure(key, op):
        items = [r["metrics"][key] for r in valid]
        # Never publish an individual real-query length via a peak.
        # Pool at least three distinct positive observations for totals.
        if private and (op is max or sum(n > 0 for n in items) < 3):
            return None
        if private:
            return 1 << (sum(items).bit_length() - 1)
        return op(items) if items else None

    return dict(
        tickets=len(group),
        frames=len(valid),
        typed=sum(bool(r["typed"]) for r in valid),
        statuses=Counter(r["status"] for r in group),
        decisions=Counter(r["decision"] for r in valid),
        validation=Counter(r["validation"] for r in valid),
        totals={k: measure(k, sum) for k in TOTALS},
        maxima={k: measure(k, max) for k in PEAKS},
    )


def state(row):
    if row["status"] != "ok":
        return row["status"]
    return "typed" if row["validation"] == "ok" else row["validation"]


def compare(groups, errors):
    changes = {}
    for name, mode, arm in sorted(groups):
        if arm != "off":
            continue
        matrix = Counter()
        directions = Counter()
        confirm = Counter()
        base = groups[(name, mode, arm)]
        scalar = groups[(name, mode, "scalar")]
        aligned = groups[(name, mode, "aligned")]
        tiny = groups[(name, mode, "tiny")]
        for old, a, b, t in zip(base, scalar, aligned, tiny, strict=True):
            for r in (a, b, t):
                key = r["ticket"][-1]
                typed = r.get("validation") == "ok"
                matrix[key + "/" + state(old) + "/" + state(r)] += 1
                if old["status"] == "memory_limit" and typed and r["decision"] == "empty":
                    confirm[key] += 1
            if a.get("decision") not in COMPLETE:
                directions["scalar_incomplete"] += 1
                continue
            if b.get("decision") not in COMPLETE:
                directions["aligned_incomplete"] += 1
                if b.get("decision") in {"workspace", "work_limit", "vertex_limit"}:
                    errors["aligned quota lost a completed proof"] += 1
                continue
            x, y = a["metrics"], b["metrics"]
            if a["decision"] != b["decision"] or any(
                x[k] != y[k]
                for k in ("vertices", "closure", "lookups", "frontier", "probes", "initialization")
            ):
                errors["different complete evidence"] += 1
            if (
                y["work"] > x["work"]
                or y["counts"] + y["spoke"] > x["counts"]
                or y["leading"] > x["leading"]
            ):
                errors["work dominance"] += 1
            directions[
                "aligned_lower"
                if y["work"] < x["work"]
                else "aligned_higher"
                if y["work"] > x["work"]
                else "equal"
            ] += 1
        changes[name + "/" + mode] = dict(status_pairs=matrix, work=directions, empty_after_memory=confirm)
    return changes


def summary(raw, source=None):
    plan = json.loads((RESULTS / "plan.json").read_bytes())
    require(plan == registration(), "registration changed")
    meta = raw["metadata"]
    require(meta["plan"] == stamp(plan), "unexpected plan")
    require(
        hexadecimal(meta["worker"], 40)
        and hexadecimal(meta["runner"], 40)
        and hexadecimal(meta["binary"], 64),
        "unidentified executable",
    )
    if source:
        require(meta["store_before"] == meta["store_after"] == STORE, "different store")
    groups, errors = frames(raw, source)
    comparisons = compare(groups, errors)
    children = raw["processes"]
    for i, p in enumerate(children):
        require(
            p["worker"] == i and all(number(p[k]) for k in ("rss", "faults_major", "faults_minor")),
            "invalid process summary",
        )
    processes = dict(
        count=len(children),
        ready=sum(p["ready"] for p in children),
        clean=sum(p["exit"] == 0 and not p["abort"] for p in children),
        exits=Counter(str(p["exit"]) for p in children),
        maxrss=max((p["rss"] for p in children), default=None),
        faults_minor=sum(p["faults_minor"] for p in children),
        faults_major=sum(p["faults_major"] for p in children),
    )
    return dict(
        format="component-results-v1",
        metadata=meta,
        attempts=len(raw["samples"]),
        processes=processes,
        errors=+errors,
        comparisons=comparisons,
        cells={"/".join(keys): totals(group, bool(source)) for keys, group in groups.items()},
        commitments=sorted(stamp(r) for r in raw["samples"]) if source else [],
    )


def read(path):
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)
