"""Compare component probes, exact complete integer answers and weaker cardinality floors."""

import argparse
from collections import Counter
from pathlib import Path
import re

from . import guarded_capture as capture, guarded_scope, product_score
from audit_pack import STORE, sha
from factor_compressed_receipts import read
from factor_compressed_verified import distribution, totals
from factor_diagnostic import encoded, write
from factor_panel import work
from factor_scope import digest, require
from run import TRIPLES

HEADER = rb"plan_trace strategy=count-product-guarded patterns=(\d+) in=1 out=(\d) us=\d+ descriptor_bytes=(\d+)"
WORK = rb" components=(\d+) seeks=(\d+) counts=(\d+)"
ACCEPTED = re.compile(HEADER + WORK + rb" bits=(\d+) materialized_rows=0")
OVERFLOW = re.compile(HEADER + WORK + rb" outcome=overflow")
DECLINED = re.compile(HEADER + rb" outcome=budget")
KEYS = ("descriptor_bytes", "components", "seeks", "counts")


def direct(raw, row):
    if b"strategy=optional-mass " not in raw:
        return "fallback" if row["status"] == "ok" else "unconfirmed"
    try:
        probes = work(raw)
    except ValueError:
        return "invalid_direct"
    if not probes or probes["exceptions"] or probes["repeated"] or probes["corrections"]:
        return "invalid_direct"
    row["work"] = {k: probes[k] for k in KEYS}
    return "direct"


def route(raw, mode, item, row):
    if b"strategy=count-product-wide " in raw:
        return "unexpected_wide"
    stages = [s for s in raw.splitlines() if s.startswith(b"plan_trace strategy=count-product-guarded ")]
    if not stages:
        return direct(raw, row)
    if len(stages) != 1 or mode != "guarded" or item.shape is None:
        return "invalid_route"
    line, = stages
    if refused := DECLINED.fullmatch(line):
        patterns, out, required = map(int, refused.groups())
        if patterns != item.shape.atoms or out or not required:
            return "invalid_refusal"
        return "declined_" + direct(raw, row)
    checked = ACCEPTED.fullmatch(line) or OVERFLOW.fullmatch(line)
    if not checked or b"strategy=optional-mass " in raw:
        return "invalid_trace"
    patterns, solution, size, components, seeks, counts, *extra = map(int, checked.groups())
    if patterns != item.shape.atoms or not size or not 1 <= components <= item.shape.components:
        return "invalid_shape"
    if extra:
        bits, = extra
        if (solution != 1 or bits > 128 or ("number" in row and bits != row["number"].bit_length())
                or (bits and components != item.shape.components)):
            return "invalid_answer"
    elif solution or row["status"] != "storage_error" or components != item.shape.components:
        return "invalid_error"
    row["work"] = dict(zip(KEYS, (size, components, seeks, counts), strict=True))
    return "guarded" if extra else "overflow"


def valid_work(shape, work, number):
    if not shape:
        return True
    return (1 <= work["components"] <= shape.components
            and (not number or work["components"] == shape.components)
            and work["counts"] <= shape.atoms + shape.largest * work["seeks"])


def score(path, packet, item, mode):
    row = product_score.score(path, packet, item, mode)
    if row["route"] != "unstarted":
        row["route"] = route((path / "trace").read_bytes(), mode, item, row)
        if "work" in row and not valid_work(item.shape, row["work"], row.get("number")):
            row["route"] = "invalid_work"
    return row


def witness(item, row):
    if "number" not in row:
        return row["status"]
    if item.exact:
        return product_score.compare(row, item.lower)
    return "compatible" if row["number"] >= item.lower else "contradiction"


def comparison(a, b):
    if "number" not in a or "number" not in b:
        return "incomplete"
    if a["number"] != b["number"]:
        return "mismatch"
    if a["route"] != "direct" or b["route"] != "guarded":
        return "different_strategy"
    return "checked" if a["work"] == b["work"] else "different_work"


def summarize(items, lookup, independent):
    modes, agreement, transitions = {}, Counter(), Counter()
    peaks = []
    for mode in capture.MODES:
        rows = [lookup[p.query, mode] for p in items]
        lengths = (product_score.compare(r, independent.get(p.key)) for p, r in zip(items, rows, strict=True))
        native = (witness(p, r) for p, r in zip(items, rows, strict=True))
        modes[mode] = dict(attempts=len(rows), statuses=Counter(r["status"] for r in rows),
                           routes=Counter(r["route"] for r in rows),
                           shutdown=Counter(r.get("shutdown", "unstarted") for r in rows),
                           independent=Counter(lengths), index=Counter(native), work=totals(rows, "work"),
                           budget=totals(rows, "memory", ("request", "v", "saturated", "force_rows", "limit_bytes")),
                           peak=distribution(r["memory"]["peak_reserved_bytes"] for r in rows if r.get("memory")),
                           samples=sum(r.get("process", {}).get("readings", 0) for r in rows),
                           unavailable=sum(r.get("process", {}).get("unavailable", 0) for r in rows),
                           process={k: distribution(r["process"][k] for r in rows if k in r.get("process", {}))
                                    for k in ("rss", "footprint", "growth_footprint", "growth_rss")})
    for p in items:
        a, b = (lookup[p.query, mode] for mode in capture.MODES)
        transitions[f"{a['status']} to {b['status']}"] += 1
        state = comparison(a, b)
        agreement[state] += 1
        if state == "checked" and a.get("memory") and b.get("memory"):
            peaks.append(b["memory"]["peak_reserved_bytes"] - a["memory"]["peak_reserved_bytes"])
    return dict(assigned=len(items), transitions=transitions, comparisons=agreement,
                matched_peak_change=distribution(peaks), modes=modes)


def reduce(folder, items, history, independent):
    plan = capture.register(items)
    require(read(folder / "schedule.json") == plan and read(folder / "previous.json") == history)
    meta = read(folder / "complete.json")
    require(meta["worker"]["revision"] == capture.REVISION and sha(meta["worker"]["sha256"]))
    require(meta["source"] in (None, dict(triples=TRIPLES, manifest=STORE)))
    require(history["blocked"] is None or meta["source"] is None)
    replies = {}
    for i, (p, mode) in enumerate(capture.tasks(items)):
        entry = read(folder / f"{i:03}.json")
        if meta["source"] is None:
            require(entry["reply"]["status"] in ("space", "window"))
        if history["blocked"]:
            require(entry["reply"]["status"] == history["blocked"])
        replies[p.query, mode] = score(folder / f"{i:03}", entry, p, mode)
    require(len(replies) == plan["attempts"])
    witnesses = [(p.key, independent.get(p.key)) for p in items]
    conflicts = sum(p.key in independent and (p.lower > independent[p.key] or
                    (p.exact and p.lower != independent[p.key])) for p in items)
    over = [p for p in items if p.lower.bit_length() > 64]
    return dict(worker=meta["worker"], previous=history, schedule=digest(encoded(plan)),
                archive=capture.prior.archive(folder), receipts=digest(encoded(list(replies.values()))),
                witnesses=digest(encoded(witnesses)), conflicts=conflicts,
                independent=sum(p.key in independent for p in items),
                aggregate=summarize(items, replies, independent), wide=summarize(over, replies, independent),
                tiers={t: summarize([p for p in items if p.tier == t], replies, independent)
                       for t in sorted({p.tier for p in items})})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "private", "primary", "rematch", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    values, header = product_score.reconcile(args.checkout, {})
    selected = list(guarded_scope.requests(args.checkout))
    before = capture.previous(args.primary, args.rematch)
    report = reduce(args.private, selected, before, values)
    write(args.output, dict(report, independent_sources=header))
