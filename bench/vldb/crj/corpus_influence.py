#!/usr/bin/env python3
"""Reconcile every serial WDBench clock and test sensitivity to order, I/O and restart allocation."""
import argparse
from collections import Counter
from dataclasses import asdict
from pathlib import Path
import sys

import corpus
import corpus_order as order
import corpus_pack as cp
import corpus_phases as phases
from corpus_pack import digest, encoded, require
from corpus_sensitivity import charge_ceiling, intervening, omissions, orientation, read_bounds, restart_sensitivity, slot_floor

WITNESS = "c2rpqs/143"
COMPONENTS = ("typed_ns", "same_failure_ns", "meter_gap_ns", "unpaired_wall_ns")


def changes(a, b):
    """Compare identical dispositions only. Unclocked pairs and transitions keep their full walls."""
    wall = b.wall_ns - a.wall_ns
    paired = a.status == b.status and a.meter_ns is not None and b.meter_ns is not None
    typed = paired and a.status == "ok"
    inner = b.meter_ns - a.meter_ns if paired else 0
    return dict(typed_ns=inner if typed else 0, same_failure_ns=inner if paired and not typed else 0,
                meter_gap_ns=wall - inner if paired else 0, unpaired_wall_ns=0 if paired else wall,
                wall_ns=wall, matched=int(typed), paired_meter=int(paired),
                triggers=b.triggers_restart - a.triggers_restart, follows=b.after_restart - a.after_restart,
                control_triggers=a.triggers_restart, candidate_triggers=b.triggers_restart,
                control_follows=a.after_restart, candidate_follows=b.after_restart)


def deletion(control, candidate, totals):
    """Keep other clocks fixed under a common charge or free allocation to affected restarts."""
    alone = candidate.job_ns - control.job_ns - totals["wall_ns"]
    charge_cap = charge_ceiling((control, candidate))
    result = dict(job_without_wall_ns=alone)
    for label in ("triggers", "follows"):
        corrected = alone - charge_cap * totals[label]
        result[label + "_range_ns"] = [min(alone, corrected) - 2 * order.SECOND,
                                       max(alone, corrected) + 2 * order.SECOND]
        left = control.post_budget[1] if totals["control_" + label] else 0
        right = candidate.post_budget[1] if totals["candidate_" + label] else 0
        result[label + "_free_ns"] = [alone - right - 2 * order.SECOND, alone + left + 2 * order.SECOND]
    return result


def compare(control, candidate, active):
    require(list(control.slots) == list(candidate.slots), "candidate order")
    keys = list(control.slots)
    left, right = control.slots, candidate.slots
    diffs = {k: changes(left[k], right[k]) for k in keys}
    job = candidate.job_ns - control.job_ns
    cap = charge_ceiling((control, candidate))
    residual = candidate.residual - control.residual
    exchange = sum(d["wall_ns"] for d in diffs.values())
    require(exchange + residual == job, "job residual")
    require(sum(d["triggers"] for d in diffs.values()) == sum(d["follows"] for d in diffs.values())
            == candidate.restarts - control.restarts, "restart attribution")

    def summarize(selected):
        totals = {k: sum(diffs[i][k] for i in selected) for k in diffs[keys[0]]}
        require(sum(totals[k] for k in COMPONENTS) == totals["wall_ns"], "wall components")
        matched = [k for k in selected if diffs[k]["matched"]]

        def reads(items, field):
            return read_bounds(*([(getattr(arm[k], field), arm[k].read_bytes) for k in items] for arm in (left, right)))

        return dict(slots=len(selected), delta=totals,
                    dispositions=Counter(left[k].status + "/" + right[k].status for k in selected),
                    wall_read_sensitivity=reads(selected, "wall_ns"), typed_read_sensitivity=reads(matched, "meter_ns"),
                    wall_gains_ns=-sum(min(0, diffs[k]["wall_ns"]) for k in selected),
                    wall_losses_ns=sum(max(0, diffs[k]["wall_ns"]) for k in selected),
                    delete=deletion(control, candidate, totals))

    outside = [k for k in keys if k not in active]
    neither = [k for k in outside if not (left[k].read_bytes or right[k].read_bytes)]
    quiet = [k for k in neither if not any(s.pgmajfault or s.max_events for s in (left[k], right[k]))]
    groups = dict(all=keys, active=active, witness=[WITNESS], other_active=[k for k in active if k != WITNESS],
                  outside=outside, outside_no_reads=neither, outside_quiet=quiet,
                  outside_with_reads=[k for k in outside if left[k].read_bytes or right[k].read_bytes])
    strata = {name: summarize(items) for name, items in groups.items()}
    for parent, a, b in (("all", "active", "outside"), ("active", "witness", "other_active"),
                          ("outside", "outside_no_reads", "outside_with_reads")):
        for field in strata[parent]["delta"]:
            require(strata[parent]["delta"][field] == strata[a]["delta"][field] + strata[b]["delta"][field],
                    "partition drift")
    influence = {}
    for name in ("all", "active", "outside", "outside_no_reads"):
        selected = set(groups[name])
        influence[name] = {f: omissions({k: d[f] if k in selected else 0 for k, d in diffs.items()})
                           for f in ("wall_ns", "typed_ns")}
    return dict(job_ns=job, residual_ns=residual, exchange_ns=exchange, restart_charge_ceiling_ns=cap,
                strata=strata, omissions=influence)


def independent(pair, runs, references):
    """Count the union of independently typed slots once across the reference engines."""
    left, right = pair
    common = {k for k in left.slots if left.slots[k].status == right.slots[k].status == "ok"}
    results = [next(iter(runs[j.tag]["evidence"]["modes"].values()))["outcomes"] for j in pair]
    matched = {}
    for label, ref in references.items():
        matched[label] = {k for k in common if isinstance(ref.get(k), list)}
        require(all(ref[k] == results[0][k] == results[1][k] for k in matched[label]), "independent answer")
    checked = set.union(*matched.values())
    return dict(typed=len(common), independent=len(checked), overlap=sum(map(len, matched.values())) - len(checked),
                checked_by={name: sorted(keys) for name, keys in matched.items()},
                unreferenced=len(common - checked), rows_checked=sum(results[0][k][0] for k in checked),
                rows_unreferenced=sum(results[0][k][0] for k in common - checked))


def ledger(pair, active, static, combined, checked, observer=None):
    a, b = pair
    cols = ("ids_ratio_ppm", "http_ratio_ppm", "combined_ppm", "ids_over_http_factor_ppm")
    lines = []
    for position, (k, left) in enumerate(a.slots.items(), 1):
        right = b.slots[k]
        delta = changes(left, right)
        row = dict(case=k, position=position, active=int(k in active), witness=int(k == WITNESS),
                   static_sites=len(static[k]["sites"]), static_both=int(any(s.endswith("/both") for s in static[k]["sites"])))
        row.update({label + "_match": int(k in keys) for label, keys in checked.items()})
        for label, values in (("control", asdict(left)), ("candidate", asdict(right)), ("delta", delta)):
            row.update({f"{label}_{field}": v for field, v in values.items()})
        if observer:
            middle = observer.slots[k]
            row.update({f"observer_{field}": v for field, v in asdict(middle).items()})
            matched = delta["matched"] and middle.status == "ok"
            row["observer_minus_base_ns"] = middle.meter_ns - left.meter_ns if matched else None
            row["candidate_minus_observer_ns"] = right.meter_ns - middle.meter_ns if matched else None
        row["wall_floor_Bps"] = slot_floor(left, right, delta["wall_ns"])
        row["matched_floor_Bps"] = slot_floor(left, right, delta["typed_ns"])
        for label, value in deletion(a, b, delta).items():
            if type(value) is list:
                row[label + "_low"], row[label + "_high"] = value
            else:
                row[label] = value
        row.update({f: combined.get(k, {}).get(f) for f in cols})
        if not lines:
            lines.append("\t".join(row))
        lines.append("\t".join(str(x) if x is not None else "" for x in row.values()))
    return ("\n".join(lines) + "\n").encode()


def analyze(folder, runs, hashes, policy, source=None):
    checked = order.report(runs, hashes, policy)
    references, sources = corpus.reference_sets(None)
    require(checked["comparisons"], "no paired sweeps")
    active = [k for k, batches in runs[corpus.OBSERVER]["observations"].items() if any(b["eligible"] for b in batches)]
    static = cp.pinned(cp.RESULTS / "crj-reference/static.json", corpus.observe.STATIC_SHA256)["records"]
    require(WITNESS in active and len(active) == len(set(active)), "observer cohort")
    pairs, jobs, comparisons = {}, {}, {}
    observer = None
    for mode, pair in checked["comparisons"].items():
        tags = [pair[role] for role in ("control", "candidate")]
        if source:
            for tag in tags + ([corpus.OBSERVER] if mode == "ids" else []):
                phases.publish(folder, source, runs[tag])
        left, right = pairs[mode] = tuple(phases.Job(folder, runs, t) for t in tags)
        jobs.update({r.tag: r.audit for r in (left, right)})
        comparisons[mode] = compare(left, right, active)
        comparisons[mode]["answers"] = independent(pairs[mode], runs, references)
        if mode == "ids":
            observer = phases.Job(folder, runs, corpus.OBSERVER)
            sequence = checked["sequence"]
            require(sequence.index(left.tag) < sequence.index(observer.tag) < sequence.index(right.tag),
                    "observer placement")
            jobs[observer.tag] = observer.audit
            comparisons[mode]["intervening"] = intervening(left, observer, right, active, static)
    cross, combined = {}, {}
    if set(pairs) == set(order.MODES):
        cross, combined = orientation(pairs, active, static)
        cross["first_modes"] = checked["order_sensitivity"]["first_modes"]
        cross["restart_models"] = {side: restart_sensitivity(pairs["http"][i], pairs["ids"][i])
                                   for i, side in enumerate(("control", "candidate"))}
    tables = {m: ledger(pair, active, static, combined, comparisons[m]["answers"]["checked_by"],
                        observer if m == "ids" else None) for m, pair in pairs.items()}
    result = dict(format="crj-influence-v1", policy=policy, active=active, jobs=jobs, comparisons=comparisons,
                  cross_interface=cross, pending=checked["pending"], packs_sha256=checked["packs_sha256"],
                  static_sha256=corpus.observe.STATIC_SHA256, reference_sha256=sources,
                  ledger_tsv_sha256={m: digest(r) for m, r in tables.items()})
    return result, tables


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--policy", required=True, choices=cp.POLICIES)
    p.add_argument("--complete", action="store_true")
    action = p.add_mutually_exclusive_group()
    action.add_argument("--verify", type=Path)
    action.add_argument("--pack", type=Path)
    action.add_argument("--rows", choices=order.MODES)
    args = p.parse_args()
    runs, hashes = corpus.load(args.folder)
    result, rows = analyze(args.folder, runs, hashes, args.policy, args.pack)
    if args.verify:
        require(args.verify.read_bytes() == encoded(result), "influence report drift")
    elif args.rows:
        require(args.rows in rows, "missing interface")
        sys.stdout.buffer.write(rows[args.rows])
    elif not args.pack:
        sys.stdout.buffer.write(encoded(result))
    if args.complete and result["pending"]:
        raise SystemExit("incomplete influence report")


if __name__ == "__main__":
    main()
