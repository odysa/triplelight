"""Replay private worker frames and account for all assigned chain attempts."""

import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path

from chain_driver import FIELDS
from chain_plan import ARMS, QUOTAS, WORK, open_panel, schedule
from component_driver import header
from component_plan import BYTES, CAP, STORE, digest, encoded, print_json, require, stamp
from component_report import NO_FRAME, STATES, hexadecimal, number
from run import check_body

DECISIONS = {"none", "complete", "aborted", "row_limit", "work_limit", "workspace", "overflow"}
MISSED = NO_FRAME | {"memory_guard", "monitor_error", "unknown_host"}
TOTALS = FIELDS[:10] + ["admitted", "unwound", "refusals", "refused", "flat", "materialized"]


def fixture_digest(i):
    """Direct integer product on the two-node SCC, then the independent product control."""
    columns, rows = [
        (["x"], [(x,) for x in "ab"] * 4),
        (["x", "y"], [("a", "d"), ("b", "e")] * 2),
        (["x", "y"], [(x, y) for x in "ab" for y in "bc"]),
    ][i]
    result = sha256(json.dumps(columns).encode())
    for row in sorted(rows):
        result.update(b"\n" + encoded([dict(type="uri", value=f"urn:{v}") for v in row]))
    return [len(rows), result.hexdigest()]


def opening(folder, n, job, row):
    """Check archived bytes separately from the sensitive transcript."""
    line = (folder / f"{n:03d}.frame").read_bytes()
    record = header(line, FIELDS)
    require(row["frame"] == digest(line) and all(record[k] == row[k] for k in record), "frame mismatch")
    path = folder / f"{n:03d}.body"
    body = path.read_bytes() if path.exists() else b""
    require(row["body"] == digest(body) and len(body) == row["size"], "reply mismatch")
    checked = check_body(body, job.variables, CAP, row["rows"]) if body else {"status": "no_body"}
    require(checked["status"] == row["validation"] and encoded(checked.get("typed")) == encoded(row["typed"]),
            "changed parser result")


def inspect(row, job, synthetic):
    problems = []

    def check(condition, problem):
        if not condition:
            problems.append(problem)

    cap, _, i, arm = row["ticket"]
    status = row["status"]
    require(status in STATES | MISSED, "unknown status")
    active = job.accepted and arm != "off"
    if status in MISSED:
        require(not any(k in row for k in ("metrics", "typed", "decision")), "data without a frame")
        check(not synthetic, "missing fixture")
        return problems
    decision, m = row["decision"], row["metrics"]
    require(decision in DECISIONS and set(m) == set(FIELDS) and all(map(number, m.values())), "counters")
    require(hexadecimal(row["body"], 64) and hexadecimal(row["frame"], 64), "missing body hashes")
    require(number(row["rows"]) and number(row["size"]), "sizes")
    check(row["size"] <= BYTES and (status == "ok") == bool(row["size"]), "partial frame")
    if status == "ok":
        check(row["rows"] == job.rows <= CAP, "different cardinality")
        check(row["validation"] in {"ok", "unsupported_bnode"}, "malformed answer")
        if row["validation"] == "ok":
            t = row["typed"]
            require(type(t) is list and len(t) == 2 and hexadecimal(t[1], 64), "signature")
            check(t[0] == row["rows"], "typed cardinality")
        else:
            check(row["typed"] is None, "unverified signature")
    else:
        check(row["validation"] == "no_body" and row["typed"] is None, "partial answer")
    check(not any(m[k] for k in ("reserved", "spill", "live", "aborted_spill", "cleanup", "saturated")),
          "unreleased memory or spill")
    check(m["peak"] <= cap << 20 and max(m["unwound"], m["peak"]) <= m["admitted"], "memory cap")
    check(m["work"] == sum(m[k] for k in FIELDS[1:10]) <= WORK and m["staged"] <= CAP, "work accounting")
    if decision == "none":
        check(m["work"] == 0, "inactive costs")
    else:
        check(active, "unexpected activation")
    if decision == "complete":
        check(m["staged"] == job.rows, "incorrect staged length")
        check(status != "ok" or row["rows"] == m["staged"], "output length")
    if decision == "work_limit":
        check(m["work"] == WORK, "early work limit")
    if decision == "row_limit":
        check(m["staged"] == CAP, "early row limit")
    if decision == "aborted":
        check(status in {"timeout", "cancelled", "storage_error"}, "lost abort")
    if synthetic:
        check(decision == ("complete" if active else "none"), "fixture admission")
        check(status == "ok" and row["typed"] == fixture_digest(i), "fixture answer")
    return problems


def pooled(rows):
    frames = [r for r in rows if "decision" in r]
    result = dict(assigned=len(rows), outcomes=Counter(r["status"] for r in rows), frames=len(frames),
                  decisions=Counter(r["decision"] for r in frames),
                  complete_delivery=sum(r["decision"] == "complete" and r["status"] == "ok" for r in frames),
                  valid_typed=sum(r["validation"] == "ok" for r in frames))
    # Omit per-source counters and partially completed groups.
    if len(frames) == len(rows) > 1 and len(result["decisions"]) == 1:
        result.update(total={k: sum(r["metrics"][k] for r in frames) for k in TOTALS},
                      peak_max=max(r["metrics"]["peak"] for r in frames))
    return result


def process_summary(samples, children, interrupted):
    expected = []
    for n, row in enumerate(samples):
        group = row["ticket"][:2]
        if not n or group != samples[n-1]["ticket"][:2] or samples[n-1]["status"] in MISSED:
            expected.append((n, group))
    if not interrupted:
        require([(p["first"], p["group"]) for p in children] == expected, "worker accounting")
    for p in children:
        require(all(number(p[k]) for k in ("rss", "faults_minor", "faults_major"))
                and samples[p["first"]]["ticket"][:2] == p["group"], "process meter")
    return dict(assigned=len(children), ready=sum(p["ready"] for p in children),
                clean=sum(p["exit"] == 0 and not p["abort"] for p in children),
                exit=Counter(str(p["exit"]) for p in children),
                maxrss=max((p["rss"] for p in children), default=None),
                faults_minor=sum(p["faults_minor"] for p in children),
                faults_major=sum(p["faults_major"] for p in children))


def receipts(data, plan, jobs, synthetic, folder=None):
    meta, processes, samples = data["metadata"], data["processes"], data["samples"]
    require(meta["plan"] == stamp(plan) and hexadecimal(meta["binary"], 64)
            and all(hexadecimal(meta[k], 40) for k in ("runner", "worker")), "changed provenance")
    if not synthetic:
        require(meta["store_before"] == meta["store_after"] == STORE and folder, "store or openings")
    require(len(samples) == plan["attempts"], "missing ticket")
    groups, checked, failures, random = defaultdict(list), defaultdict(set), Counter(), set()
    for n, (ticket, row) in enumerate(zip(schedule(), samples, strict=True)):
        cap, delivery, i, arm = ticket
        job = jobs[i]
        require(row["ticket"] == list(ticket) and row["query"] == digest(job.text)
                and row["group"] == job.cohort, "changed assignment")
        require(hexadecimal(row["opening"], 64) and row["opening"] not in random, "missing opening")
        random.add(row["opening"])
        failures.update(inspect(row, job, synthetic))
        if folder and row["status"] in STATES:
            opening(folder, n, job, row)
        if row.get("typed") is not None:
            checked[i].add(tuple(row["typed"]))
        groups[f"{job.cohort}/{cap}/{delivery}/{arm}"].append(row)
    for values in checked.values():
        if len(values) > 1:
            failures["typed disagreement"] += 1
    proc = process_summary(samples, processes, meta["latched"] is not None)
    if synthetic and (proc["clean"] != 4 or proc["assigned"] != 4 or proc["ready"] != 4):
        failures["fixture worker exits"] += 1
    return dict(format="chain-results-v1", metadata=dict(meta), synthetic=synthetic, attempts=len(samples),
                processes=proc, issues=failures, cells={k: pooled(v) for k, v in groups.items()},
                commitments=sorted(stamp(r) for r in samples))


def verify(record):
    plan, _, _ = open_panel(None, None)
    meta, proc = record["metadata"], record["processes"]
    require(record["format"] == "chain-results-v1" and meta["plan"] == stamp(plan)
            and record["attempts"] == plan["attempts"], "wrong experiment")
    require(all(hexadecimal(meta[k], 40) for k in ("runner", "worker")) and hexadecimal(meta["binary"], 64),
            "missing source")
    if not record["synthetic"]:
        require(meta["store_before"] == meta["store_after"] == STORE, "store change")
    require(len(record["commitments"]) == len(set(record["commitments"])) == plan["attempts"]
            and all(hexadecimal(x, 64) for x in record["commitments"]), "commitments")
    require(0 <= proc["clean"] <= proc["assigned"] and 0 <= proc["ready"] <= proc["assigned"]
            and sum(proc["exit"].values()) == proc["assigned"], "process counts")
    expected = {f"{label}/{cap}/{delivery}/{arm}": (n, cap) for label, n in [("connected", 2), ("control", 1)]
                for cap in QUOTAS for delivery in plan["deliveries"] for arm in ARMS}
    require(record["cells"].keys() == expected.keys(), "incomplete matrix")
    for name, (n, cap) in expected.items():
        c = record["cells"][name]
        require(c["assigned"] == n == sum(c["outcomes"].values()) and c["outcomes"].keys() <= STATES | MISSED
                and sum(c["decisions"].values()) == c["frames"] == sum(v for k, v in c["outcomes"].items() if k in STATES)
                and c["decisions"].keys() <= DECISIONS, "cell denominator")
        require(0 <= c["valid_typed"] <= c["outcomes"].get("ok", 0)
                and 0 <= c["complete_delivery"] <= min(c["decisions"].get("complete", 0),
                                                      c["outcomes"].get("ok", 0)), "invalid credit")
        totals = n == c["frames"] > 1 and len(c["decisions"]) == 1
        require(("total" in c) == ("peak_max" in c) == totals, "wrong pooling")
        if totals:
            t = c["total"]
            require(set(t) == set(TOTALS) and all(map(number, t.values())) and number(c["peak_max"]),
                    "total format")
            require(t["work"] == sum(t[k] for k in FIELDS[1:10]) <= n * WORK and c["peak_max"] <= cap << 20,
                    "work or memory")
    require(not record["issues"], "unresolved semantic or resource disagreement")


def load(path):
    return json.loads(gzip.decompress(path.read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("derive", "replay", "verify"))
    cli.add_argument("path", type=Path)
    cli.add_argument("--roster", type=Path, nargs=2)
    cli.add_argument("--output", type=Path)
    opts = cli.parse_args()
    if opts.action == "verify":
        verify(json.loads(opts.path.read_bytes()))
    else:
        pinned, cases, fixture = open_panel(*(opts.roster or (None, None)))
        result = receipts(load(opts.path), pinned, cases, fixture is not None, opts.path.parent if opts.roster else None)
        if opts.action == "derive":
            print_json(result)
        else:
            verify(result)
            require(encoded(result) == encoded(json.loads(opts.output.read_bytes())), "changed summary")
