"""In-memory adversarial checks for replay.py --self-test. No tools, files or clocks."""

from collections import Counter
from copy import deepcopy
from fractions import Fraction
from functools import partial

import audit
import scores
from scores import check


def numeric_edges():
    for n in (2, 4, 8):
        check(scores.gm([Fraction(200001, 200000)] * n) == 1.0, "round even low")
        check(scores.gm([Fraction(200003, 200000)] * n) == 1.00002, "round even high")
        check(scores.gm([Fraction(1, 16), Fraction(16)] * (n // 2)) == 1.0, "reciprocals")
    p = scores.quantiles(range(1, 193), "ns")
    check(p == {"p50_ns": 96, "p95_ns": 183, "p99_ns": 191}, "nearest ranks")
    check(scores.quantiles(range(1, 25), "ns")["p99_ns"] == 24, "short tail")


def balance(study):
    by_cell = {}
    leaders = {}
    for job in audit.schedule(study):
        if job["block"] == -1:
            continue
        key = job["scale"], job["block"]
        leading = leaders.setdefault(key, job["api"])
        cell = (job["scale"], job["api"], leading)
        by_cell.setdefault(cell, {}).setdefault(job["block"], []).append(job["arm"])
    check(len(by_cell) == 8, "missing leading API cell")
    for rows in by_cell.values():
        positions, adjacent = Counter(), Counter()
        for row in rows.values():
            positions.update(enumerate(row))
            adjacent.update(zip(row, row[1:]))
        check(len(positions) == 16 and set(positions.values()) == {1}, "position balance")
        check(len(adjacent) == 12 and set(adjacent.values()) == {1}, "adjacency balance")


def mutations(
    study, proof, bundle, refs, receipts, calls, raw, results, check_tables, entry, check_archive
):
    numeric_edges()
    balance(study)
    count = 0

    def reject(reason, fn, *args):
        nonlocal count
        try:
            fn(*args)
        except ValueError:
            count += 1
        else:
            raise ValueError(f"mutation accepted: {reason}")

    gates = partial(audit.gates, study=study)
    validate = partial(audit.validate, study=study)
    other = "count" if study == "visible" else "visible"
    reject("study intent swap", audit.gates, proof, refs, bundle, other)
    reject("study schedule swap", audit.validate, refs, receipts, calls, other)
    changed = deepcopy(entry)
    changed["summary"]["primary"][0]["gm"] = 7.0
    reject("archived primary", check_archive, changed, results)
    changed = deepcopy(entry)
    changed["tables_sha256"]["losses.tsv"] = "0" * 64
    reject("archived loss ledger", check_archive, changed, results)
    changed = deepcopy(proof)
    changed["binary_sha256"]["embedded_bench"] = "f" * 64
    reject("binary", gates, changed, refs, bundle)
    changed = deepcopy(bundle)
    changed["small"]["expected.tsv"] += "\n"
    reject("reference", audit.references, changed)
    for section, scale, key, bad in (
        ("jena", "large", "matched", 26),
        ("jena", "small", "verified", proof["jena"]["large"]["verified"]),
        ("graph", "large", "sorted_sha256", "0" * 64),
        ("graph", "small", "triples", 1112.0),
    ):
        changed = deepcopy(proof)
        changed[section][scale][key] = bad
        reject(section + key, gates, changed, refs, bundle)
    changed = deepcopy(proof)
    changed["protocol"]["primary"] = "select fastest contrast"
    reject("primary", gates, changed, refs, bundle)
    changed = dict(proof, source_sha256="0" * 64)
    reject("source", gates, changed, refs, bundle)
    reject("missing worker", validate, refs, receipts[:-1], calls)
    reject("incomplete", validate, refs, receipts, calls[:-1])
    reject("appended repeated responses", validate, refs, receipts, calls + calls[:54])

    # Replace a complete receipt in memory and bypass packet/file checksums.
    for i, change in (
        (0, dict(phase="timed")),
        (0, dict(worker=False)),
        (0, dict(order=list(reversed(receipts[0]["order"])))),
        (0, dict(calls_sha256="0" * 64)),
        (0, dict(wall_ns=receipts[0]["query_ns"] - 1)),
        (0, dict(peak_bytes=0)),
        (0, dict(serial_qps=1.0)),
        (1, dict(dispatch_ns=receipts[0]["wall_ns"])),
        (2, dict(env=receipts[3]["env"])),
        (4, dict(exit=0)),
        (16, dict(job=receipts[17]["job"])),
        (16, dict(env=receipts[0]["env"])),
    ):
        modified = receipts.copy()
        modified[i] = dict(receipts[i], **change)
        reject(str(change.keys()), validate, refs, modified, calls)

    # Reseal each call stream. Reference and protocol checks must still reject altered content.
    for i, change in (
        (0, dict(key="front0b")),  # identical answer bytes, different query
        (0, dict(ok=1)),
        (0, dict(ok=False)),
        (0, dict(ns=True)),
        (0, dict(rows=None)),
        (0, dict(sha256="0" * 64)),
        (1, dict(size=0)),
        (2, dict(worker=2)),
        (27, dict(sweep=0)),
        (109, dict(trace=calls[163]["trace"])),  # M must decline grouped mixed
        (163, dict(trace=calls[109]["trace"])),  # U must count mixed prefixes
        (164, dict(trace=calls[162]["trace"])),  # blocked U cannot use the grouped route
        (2, dict(trace=calls[164]["trace"])),  # V must emit even on blocked keys
        (216, dict(code=206)),
        (216, dict(media="text/html")),
        (216, dict(drop_ns=1)),
        (864, dict(trace=calls[0]["trace"])),
        (864, dict(ordinal=1)),
        (864, dict(ns=calls[864]["ns"] + 1)),
    ):
        altered = calls.copy()
        altered[i] = dict(calls[i], **change)
        modified = receipts.copy()
        worker = i // 54
        group = altered[worker * 54 : (worker + 1) * 54]
        commitment = audit.sha(b"".join(map(audit.line, group)))
        modified[worker] = dict(receipts[worker], calls_sha256=commitment)
        reject(str(change.keys()), validate, refs, modified, altered)

    for name in results:
        modified = dict(raw)
        modified[name] = modified[name].split(b"\n", 1)[-1]
        reject(name, check_tables, modified, results)
    return count
