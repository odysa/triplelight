"""Derive or verify pooled cells, retaining a salted commitment per call.

Individual counters, timestamps, source lengths and openings stay private.
"""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from . import receipt
from .selection import cases, matrix, read_lengths, require, selection, signature

STATS = (
    "peak_reserved_bytes", "admitted_bytes", "refused_bytes", "unwound_bytes",
    "materialized_rows", "materialized_bytes", "flat_rows", "flat_bytes",
    "peak_spill_bytes", "spill_bytes", "aborted_spill_bytes",
    "packed_index_bytes", "spill_replacement_requested_bytes",
    "spill_replacement_committed_bytes", "spill_trial_consumed_bytes",
    "spill_replay_consumed_bytes", "spill_checkpoint_rows", "spill_skipped_probe_bytes",
    "spill_price_positions", "spill_price_evaluations",
)
EVENTS = ("spill_bytes", "packed_index_selections", "packed_index_fallbacks", "spill_trials",
          "spill_rewinds", "spill_price_evaluations", "refusals", "aborted_spill_bytes")
CLOCKS = ("query", "api_first", "binding", "encoded", "wall")


def group(label):
    _, variant, mode, _, policy, force = label
    cohort = "original" if variant == "original" else "projected" if force == "auto" else "forced"
    return "/".join((cohort, mode, policy))


def quantum(name):
    return 65536 if name.endswith("_bytes") else 1024


def rounded(rows, name):
    """Half-open bounds on the sum, with a distinct exact-zero cell."""
    active = {r["label"][0] for r in rows if r["ledger"][name]}
    if not active:
        return [0, 1]
    if len(active) < 3:
        return None
    width = quantum(name)
    lower = sum(r["ledger"][name] for r in rows)//width*width
    return [lower, lower+width]


def clock(rows, kind):
    chosen = [r for r in rows if (kind == "wall" or r["status"] == "ok")
              and (kind not in {"api_first", "binding"} or r["rows"])]
    source = "query" if kind == "api_first" else kind
    values = sorted(r[source+"_ns"]//1000 for r in chosen)
    out = dict(n=len(values))
    if len({r["label"][0] for r in chosen}) >= 3:
        for p in (50, 95, 99):
            out[f"p{p}"] = values[(len(values)*p+99)//100-1]
    return out


def cell(samples, chosen):
    wrote = [s for s in samples if s["ledger"]["spill_bytes"]]
    below = above = 0
    for sample in wrote:
        role, variant, _, cap, _, _ = sample["label"]
        require(variant != "original", "excluded shape activated")
        rows = sum(chosen[role].lengths)
        require(sample["ledger"]["materialized_rows"] >= rows, "missing completed input")
        # Both unary vectors exist together just before partitioning.
        # Count only used row headers and IDs on the 64-bit test target.
        floor = 32 * rows
        below += sample["ledger"]["peak_reserved_bytes"] < floor
        above += floor > cap << 20
    return dict(attempts=len(samples), outcomes=dict(Counter(s["status"] for s in samples)),
                clocks_us={k: clock(samples, k) for k in CLOCKS},
                totals={k: rounded(samples, k) for k in STATS},
                active={k: sum(s["ledger"][k] > 0 for s in samples) for k in EVENTS},
                ledger_peak_below_inputs=below, inputs_exceed_quota=above)


def comparisons(items):
    """Cells pool both orientations. Pair on the exact ticket except policy."""
    baseline = {}
    for label, data in items:
        if label[4] == "legacy":
            baseline[label[:4]+label[5:]] = data
    pairs = defaultdict(list)
    for label, data in items:
        if label[4] != "legacy":
            pairs[group(label)].append((baseline[label[:4]+label[5:]], data))
    return pairs


def paired(pairs):
    outcomes = Counter((a == "ok", b == "ok") for a, b in pairs)
    return dict(paired=len(pairs), common=outcomes[True, True],
                recovered=outcomes[False, True], lost=outcomes[True, False])


def contrast(pairs):
    both = [(a, b) for a, b in pairs if a["status"] == b["status"] == "ok"]
    deltas = [b["ledger"]["peak_reserved_bytes"]-a["ledger"]["peak_reserved_bytes"] for a, b in both]
    return dict(paired([(a["status"], b["status"]) for a, b in pairs]),
                lower_peak=sum(d < 0 for d in deltas), higher_peak=sum(d > 0 for d in deltas))

def observed(samples):
    def classify(row):
        if row["label"][1] == "original":
            return "excluded"
        if row["ledger"]["spill_bytes"]:
            return "wrote"
        if row["status"] == "memory_limit":
            return "refused_without_write"
        if row["status"] == "ok":
            return "no_write"
        return "other"
    labels = [classify(r) for r in samples]
    return dict(counts=dict(Counter(labels)), signature=signature(labels))


def derive(plan, capture, chosen):
    receipt.check(plan, capture)
    cells, commitments = defaultdict(list), []
    for row in capture["samples"]:
        cells[group(row["label"])].append(row)
        commitments.append([row["status"], signature(row)])
    pairs = comparisons([(tuple(r["label"]), r) for r in capture["samples"]])
    seen = observed(capture["samples"])
    release = dict(metadata=capture["metadata"], process=capture["process"], close=capture["close"],
                   attempts=commitments, commitment_sha256=signature(commitments),
                   activation=seen, matches_preflight=seen == plan["pairs"]["preflight"],
                   cells={k: cell(rows, chosen) for k, rows in cells.items()},
                   versus_legacy={k: contrast(rows) for k, rows in pairs.items()})
    verify(plan, release)
    return release


def check_cell(cell, labels):
    require(cell.keys() == {"attempts", "outcomes", "clocks_us", "totals", "active",
                            "ledger_peak_below_inputs", "inputs_exceed_quota"}, "wrong cell fields")
    outcomes = Counter(status for _, status in labels)
    require(cell["outcomes"] == outcomes and cell["attempts"] == len(labels), "lost outcomes")
    require(cell["totals"].keys() == set(STATS) and cell["active"].keys() == set(EVENTS)
            and cell["clocks_us"].keys() == set(CLOCKS), "missing cell quantities")
    for kind, summary in cell["clocks_us"].items():
        active = [row[0] for row, status in labels if (kind == "wall" or status == "ok")
                  and (kind not in {"api_first", "binding"} or row[0] != "empty")]
        names = ["p50", "p95", "p99"] if len(set(active)) >= 3 else []
        require(summary.keys() == {"n", *names} and summary["n"] == len(active)
                and all(receipt.number(summary[k]) for k in names)
                and [summary[k] for k in names] == sorted(summary[k] for k in names),
                "unexpected timing denominator")
    for name, bounds in cell["totals"].items():
        if bounds is None or bounds == [0, 1]:
            continue
        lo, hi = bounds
        require(receipt.number(lo) and receipt.number(hi) and hi-lo == quantum(name)
                and lo % quantum(name) == 0, "unexpected precision")
    require(all(receipt.number(n) and n <= len(labels) for n in cell["active"].values()), "invalid event count")
    for key in ("inputs_exceed_quota", "ledger_peak_below_inputs"):
        require(receipt.number(cell[key]) and cell[key] <= cell["active"]["spill_bytes"], "invalid overlap")


def verify(plan, release):
    """Public consistency checks. Recomputing timings requires the openings."""
    receipt.check_worker(plan, release)
    require(release.keys() == {"metadata", "process", "close", "attempts", "commitment_sha256",
                              "activation", "matches_preflight", "cells", "versus_legacy"},
            "unexpected public fields")
    items = release["attempts"]
    tickets = matrix()
    require(len(items) == len(tickets) == len({h for _, h in items})
            and all(status in receipt.STATUSES and receipt.sha(h) for status, h in items)
            and signature(items) == release["commitment_sha256"], "missing status or repeated commitment")
    outcomes = [(ticket, result) for ticket, (result, _) in zip(tickets, items, strict=True)]
    groups = defaultdict(list)
    for label, status in outcomes:
        groups[group(label)].append((label, status))
    require(release["cells"].keys() == groups.keys(), "missing cells")
    for key, labels in groups.items():
        cell = release["cells"][key]
        check_cell(cell, labels)
        if key.startswith("original/"):
            require(cell["active"]["spill_bytes"] == 0, "spill on excluded shape")
        if not key.endswith("/observed"):
            require(cell["active"]["spill_trials"] == 0, "observation on control")
    pairs = comparisons(outcomes)
    require(pairs.keys() == release["versus_legacy"].keys(), "lost comparison")
    for key, statuses in pairs.items():
        result = release["versus_legacy"][key]
        expected = paired(statuses)
        require(result.keys() == set(expected) | {"lower_peak", "higher_peak"}
                and all(result[k] == v for k, v in expected.items())
                and all(receipt.number(v) for v in result.values())
                and result["lower_peak"]+result["higher_peak"] <= result["common"], "bad comparison")
    seen = release["activation"]
    freq = seen["counts"]
    wrote = sum(cell["active"]["spill_bytes"] for cell in release["cells"].values())
    require(seen.keys() == {"signature", "counts"} and receipt.sha(seen["signature"])
            and freq.keys() <= {"excluded", "refused_without_write", "wrote", "no_write", "other"}
            and all(receipt.number(n) for n in freq.values()) and sum(freq.values()) == len(tickets)
            and freq["excluded"] == 96 and freq.get("wrote", 0) == wrote
            and release["matches_preflight"] is (seen == plan["pairs"]["preflight"]), "bad preflight comparison")


def open_capture(plan, public, capture):
    receipt.check(plan, capture)
    for key in ("metadata", "process", "close"):
        require(capture[key] == public[key], "foreign process")
    for row, pair in zip(capture["samples"], public["attempts"], strict=True):
        require(pair == [row["status"], signature(row)], "wrong opening")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    for op in ("derive", "verify", "open"):
        sub = commands.add_parser(op)
        sub.add_argument("plan", type=Path)
        if op == "derive":
            sub.add_argument("private", type=Path)
            sub.add_argument("binary", type=Path)
            sub.add_argument("source", type=Path)
            inputs = sub.add_mutually_exclusive_group(required=True)
            inputs.add_argument("--lengths", type=Path)
            inputs.add_argument("--store", type=Path)
        else:
            sub.add_argument("release", type=Path)
            if op == "open":
                sub.add_argument("private", type=Path)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_bytes())
    if args.operation == "derive":
        capture = json.loads(gzip.decompress(args.private.read_bytes()))
        lengths = read_lengths(args.binary, args.source, args.store, args.lengths)
        chosen, selected = selection(cases(args.source, "full"), lengths)
        require(plan["pairs"] == selected, "different selection or private cardinalities")
        public = derive(plan, capture, chosen)
        print(json.dumps(public, indent=2, sort_keys=True))
    else:
        public = json.loads(args.release.read_bytes())
        verify(plan, public)
        if args.operation == "open":
            capture = json.loads(gzip.decompress(args.private.read_bytes()))
            open_capture(plan, public, capture)
        scope = "private openings" if args.operation == "open" else "public commitment records"
        print(f"verified {len(public['attempts'])} {scope} in {len(public['cells'])} cells")


if __name__ == "__main__":
    main()
