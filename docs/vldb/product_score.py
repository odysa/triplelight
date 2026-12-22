"""Classify typed product results separately from strategy activation and evidence source."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from . import product_capture as capture
from .output_limits import archived, reference
from .terminal_products import jobs
from audit_pack import STORE, sha
from factor_compressed_receipts import ABORTS, memory, observed, read
from factor_compressed_verified import distribution, totals
from factor_diagnostic import encoded, write
from factor_panel import expected_document
from factor_scope import digest, require
from run import TRIPLES, unique_object
from worker import PIPE_STATUSES

WIDE = re.compile(rb"plan_trace strategy=count-product-wide patterns=([0-9]+) in=1 out=1 us=[0-9]+ "
                  rb"counts=([0-9]+) bits=([0-9]+) materialized_rows=0")


def scalar(body):
    """Accept the canonical lexical form of one xsd:integer, up to u128::MAX inclusive."""
    try:
        data = json.loads(body, object_pairs_hook=unique_object)
        value = data["results"]["bindings"][0]["n"]["value"]
        if re.fullmatch(r"0|[1-9][0-9]{0,38}", value):
            n = int(value)
            if n < 1 << 128 and data == expected_document(n):
                return n
    except (ValueError, TypeError, KeyError, IndexError, UnicodeError):
        pass
    return None


def route(raw, mode, row, item):
    stages = [s for s in raw.splitlines() if s.startswith(b"plan_trace strategy=count-product-wide ")]
    if not stages:
        if row["status"] == "ok" and mode == "wide":
            return "fallback"
        return "ordinary" if row["status"] == "ok" else "unconfirmed"
    if len(stages) != 1 or not (seen := WIDE.fullmatch(stages[0])):
        return "invalid_trace"
    patterns, probes, bits = map(int, seen.groups())
    if mode != "wide":
        return "unexpected_activation"
    if (patterns != len(item.factors) or probes > patterns or bits > 128 or (bits and probes != patterns)
            or ("number" in row and bits != row["number"].bit_length())):
        return "invalid_trace"
    row.update(probes=probes)
    return "wide"


def score(path, packet, item, mode):
    require(packet["query"] == digest(item.query) and packet["mode"] == mode)
    reply = packet["reply"]
    status = reply["status"]
    if status in {"window", "space"}:
        require(not path.exists() and set(packet) == {"query", "mode", "reply"})
        return dict(status=status, route="unstarted")
    shutdown = packet["shutdown"]
    require(status in PIPE_STATUSES | ABORTS and shutdown in {"failed", "aborted", "complete"})
    require((shutdown == "aborted") == bool(reply.get("aborted")))
    require((packet["body"] is not None) == (status == "ok"))
    row = dict(status=status, shutdown=shutdown, memory=memory(path, shutdown), process=observed(packet["samples"]))
    if status == "ok":
        number = scalar(bytes.fromhex(packet["body"]))
        if number is None or reply.get("id_rows") != 1:
            row.update(status="invalid_scalar")
        elif shutdown != "complete":
            row.update(status="failed_shutdown")
        else:
            row.update(number=number)
    row.update(route=route((path / "trace").read_bytes(), mode, row, item))
    return row


def compare(row, value):
    if value is None:
        return "unavailable"
    if "number" not in row:
        return row["status"]
    return "match" if row["number"] == value else "mismatch"


def panel(items, rows, independent):
    return dict(attempts=len(rows), status=Counter(r["status"] for r in rows),
                shutdown=Counter(r.get("shutdown", "unstarted") for r in rows),
                strategy=Counter(r["route"] for r in rows),
                snapshot=Counter(compare(r, p.count) for p, r in zip(items, rows, strict=True)),
                independent=Counter(compare(r, independent.get(p.key)) for p, r in zip(items, rows, strict=True)),
                activations=sum("probes" in r for r in rows), probes=sum(r.get("probes", 0) for r in rows),
                budget=totals(rows, "memory", ("request", "v", "saturated", "force_rows", "limit_bytes")),
                peak=distribution(r["memory"]["peak_reserved_bytes"] for r in rows if r.get("memory")),
                samples=sum(r.get("process", {}).get("readings", 0) for r in rows),
                unavailable=sum(r.get("process", {}).get("unavailable", 0) for r in rows),
                process={k: distribution(r["process"][k] for r in rows if k in r.get("process", {}))
                         for k in ("rss", "footprint", "growth_footprint", "growth_rss")})


def group(items, lookup, independent):
    transitions, external = Counter(), Counter()
    for p in items:
        before, after = (compare(lookup[p.query, mode], p.count) for mode in capture.CONTROLS)
        transitions[f"{before} to {after}"] += 1
        if p.key in independent:
            a, b = (compare(lookup[p.query, mode], independent[p.key]) for mode in capture.CONTROLS)
            external[f"{a} to {b}"] += 1
    return dict(assigned=len(items), transitions=transitions, independent_transitions=external,
                modes={m: panel(items, [lookup[p.query, m] for p in items], independent) for m in capture.CONTROLS})


def reduce(folder, items, independent):
    frozen = capture.register(items)
    require(read(folder / "schedule.json") == frozen)
    meta = read(folder / "complete.json")
    require(meta["source"] == dict(triples=TRIPLES, manifest=STORE))
    require(meta["worker"]["revision"] == capture.REVISION and sha(meta["worker"]["sha256"]))
    targets = {p.query: p for p in items}
    replies = {}
    for i, (q, mode) in enumerate(capture.assignment(items)):
        packet = read(folder / f"{i:03}.json")
        require((q, mode) not in replies)
        replies[q, mode] = score(folder / f"{i:03}", packet, targets[q], mode)
    require(len(replies) == frozen["attempts"])
    files = [(str(p.relative_to(folder)), digest(p.read_bytes())) for p in sorted(folder.rglob("*")) if p.is_file()]
    witnesses = [(p.key, independent.get(p.key)) for p in items]
    conflicts = sum(p.key in independent and independent[p.key] != p.count for p in items)
    return dict(schedule=digest(encoded(frozen)), worker=meta["worker"], archive=digest(encoded(files)),
                receipts=digest(encoded(list(replies.values()))), witnesses=digest(encoded(witnesses)),
                independent=sum(p.key in independent for p in items), conflicts=conflicts,
                aggregate=group(items, replies, independent),
                tiers={t: group([p for p in items if p.tier == t], replies, independent)
                       for t in sorted({p.tier for p in items})},
                widths={w: group([p for p in items if p.width == w], replies, independent)
                        for w in sorted({p.width for p in items})})


def reconcile(checkout, supplemental):
    """Threshold evidence alone never verifies a scalar. Quarantine unequal exact inputs."""
    sources = archived.inputs(checkout)
    known = {**sources.batches, **supplemental}
    require(len(known) == len(sources.batches) + len(supplemental))
    answers, header = reference.reconcile(sources.keys, known, sources.thresholds)
    values = {k: row.exact for k, row in answers.items() if row.exact is not None}
    return values, header


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "private", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    values, header = reconcile(args.checkout, {})
    report = reduce(args.private, jobs(args.checkout), values)
    write(args.output, dict(report, independent_sources=header))
