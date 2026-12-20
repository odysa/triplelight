#!/usr/bin/env python3
"""Bound restart exposure and serial head-of-line delay from the public WDBench receipts."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from itertools import accumulate
from math import sqrt
from pathlib import Path
import sys

import corpus
from corpus_pack import POLICIES, encoded, identity, require
from audit import status

SECOND = 10**9
PERCENTILES = (50, 95, 99)
MODES = ("ids", "http")


def quantile_bounds(walls, mutable, budget):
    """Pointwise sharp quantiles if only selected entries may absorb extra time."""
    require(len(walls) == len(mutable) and budget >= 0, "invalid residual budget")
    ordered = sorted(walls)
    candidates = sorted(w for w, eligible in zip(walls, mutable) if eligible)
    prefix = list(accumulate(candidates, initial=0))

    def possible(target, index):
        # At most index entries may remain below the target. Among entries
        # that can be lifted, choose the largest below target first.
        missing = bisect_left(ordered, target) - index
        if missing <= 0:
            return True
        end = bisect_left(candidates, target)
        if end < missing:
            return False
        return missing * target - (prefix[end] - prefix[end - missing]) <= budget

    def upper(index):
        low, high = ordered[index], ordered[-1] + budget
        while low < high:
            mid = (low + high + 1) // 2
            if possible(mid, index):
                low = mid
            else:
                high = mid - 1
        return low

    bounds = {}
    for p in PERCENTILES:
        index = (len(walls) * p - 1) // 100
        bounds[f"p{p}_ns"] = [ordered[index], upper(index)] if walls else None
    return bounds


def serial(keys, states, clocks):
    """Fixed-service accounting. Weight each request by the number of later recipients."""
    by_status = defaultdict(Counter)
    later = typed = 0
    for k in reversed(keys):
        wall = clocks[k][0]
        by_status[states[k]].update(attempts=1, wall_ns=wall, wait_ns=later * wall, typed_wait_ns=typed * wall)
        typed += int(states[k] == "ok")
        later += 1
    return dict(wait_ns=sum(row["wait_ns"] for row in by_status.values()),
                typed_wait_ns=sum(row["typed_wait_ns"] for row in by_status.values()), by_status=by_status)


def followers(keys, aborts):
    return {b for a, b in zip(keys, keys[1:]) if a in aborts}


class Sweep:
    def __init__(self, run):
        self.tag = run["tag"]
        suite, _, self.mode, _ = identity(self.tag)
        require(suite == "full", "full sweeps only")
        self.worker = run["evidence"]["modes"][self.mode]
        self.clocks = run["clocks"][self.mode]
        self.keys = list(self.clocks)
        self.outcomes = self.worker["outcomes"]
        self.states = {k: status(v) for k, v in self.outcomes.items()}
        self.typed = [k for k in self.keys if self.states[k] == "ok"]
        self.segments = self.worker["segments"]
        self.aborts = {s["last"] for s in self.segments if s["reason"] != "complete"}
        self.following = followers(self.keys, self.aborts)
        self.reverse_following = followers(self.keys[::-1], self.aborts)
        require(len(self.following) + 1 == self.worker["starts"], "restart accounting")
        self.seconds = run["utc_seconds"]["complete"] - run["utc_seconds"]["started"]
        self.residual = self.seconds * SECOND - sum(w for w, _ in self.clocks.values())
        require(self.residual + SECOND >= 0, "negative residual envelope")
        self.counts = run["counts"][self.mode]

    def exposure(self, keys):
        return dict(statuses=Counter(self.states[k] for k in keys),
                    wall=corpus.distribution(self.clocks[k][0] for k in keys),
                    typed_clock=corpus.distribution(self.clocks[k][1] for k in keys if self.states[k] == "ok"))

    def bounds(self, keys, recipients):
        return quantile_bounds([self.clocks[k][0] for k in keys],
                               [k in recipients for k in keys], self.residual + SECOND)

    def ledger(self):
        worker = 0
        slot = 0
        for i, k in enumerate(self.keys):
            if k in self.following:
                worker += 1
                slot = 0
            slot += 1
            yield (k, self.states[k], *self.clocks[k], self.counts["row_counts"][i],
                   worker + 1, slot, self.counts["sampled_peak_bytes"][i], self.segments[worker]["peak_bytes"],
                   int(k in self.following), int(k in self.reverse_following))

    def profile(self, active):
        starts = self.worker["starts"]
        restarts = starts - 1
        following = [k for k in self.keys if k in self.following]
        remaining = [k for k in self.keys if k not in self.following]
        stops = {s["last"] for s in self.segments}
        singletons = len(stops & (self.following | {self.keys[0]}))
        peaks = sorted(s["peak_bytes"] for s in self.segments)
        resources = {k: sum(s[k] for s in self.segments) if all(s[k] is not None for s in self.segments) else None
                     for k in ("read_bytes", "pgmajfault", "max_events", "oom", "oom_kill")}
        return dict(
            attempts=len(self.keys), typed=len(self.typed), elapsed_s=self.seconds,
            submitted_per_s=round(len(self.keys) / self.seconds, 6), typed_per_s=round(len(self.typed) / self.seconds, 6),
            all=self.exposure(self.keys), after_restart=self.exposure(following),
            without_restart=self.exposure(remaining),
            workers=dict(starts=starts, restarts=restarts, singletons=singletons,
                         reasons=Counter(s["reason"] for s in self.segments),
                         peak_bytes=peaks[-1], **resources,
                         **{f"p{p}_peak_bytes": peaks[(p * starts - 1) // 100] for p in PERCENTILES}),
            residual_ns=self.residual, relaxed_budget_ns=self.residual + SECOND,
            wall_plus_restart_bounds=dict(all=self.bounds(self.keys, self.following),
                                          typed=self.bounds(self.typed, self.following)),
            wall_plus_cleanup_and_restart_bounds=self.bounds(self.keys, self.aborts | self.following),
            serial=serial(self.keys, self.states, self.clocks),
            reversed_fixed_service=dict(serial=serial(self.keys[::-1], self.states, self.clocks),
                                        restarts=len(self.reverse_following),
                                        both=len(self.following & self.reverse_following),
                                        changed=len(self.following ^ self.reverse_following),
                                        active_observed=[k for k in active if k in self.following],
                                        active_reversed=[k for k in active if k in self.reverse_following]))


def ratio(before, after):
    return round(before / after, 8) if after else None


def paired(control, candidate, active):
    require(control.mode == candidate.mode and control.keys == candidate.keys, "unpaired interfaces")
    keys = control.keys
    common = [k for k in control.typed if control.outcomes[k] == candidate.outcomes[k]]

    def totals(selected):
        sums = [sum(r.clocks[k][1] for k in selected) for r in (control, candidate)]
        return dict(n=len(selected), control_ns=sums[0], candidate_ns=sums[1], ratio=ratio(*sums))

    exposure = defaultdict(list)
    for k in common:
        name = ("after" if k in control.following else "other") + "/" + (
            "after" if k in candidate.following else "other")
        exposure[name].append(k)
    quarters = [keys[len(keys) * i // 4:len(keys) * (i + 1) // 4] for i in range(4)]
    joint = set(common)
    return dict(control=control.tag, candidate=candidate.tag,
                restart_exposure_changed=[k for k in keys if (k in control.following) != (k in candidate.following)],
                all_wall_delta_ns=sum(candidate.clocks[k][0] - control.clocks[k][0] for k in keys),
                typed=totals(common), active=totals([k for k in common if k in active]),
                outside=totals([k for k in common if k not in active]),
                by_restart={name: totals(selected) for name, selected in exposure.items()},
                by_position=[totals([k for k in block if k in joint]) for block in quarters])


def crossover(controls, candidates, active, sequence):
    """Opposite interface order is a sensitivity diagnostic, never a randomization."""
    earlier = [min(series, key=lambda m: sequence.index(series[m].tag)) for series in (controls, candidates)]
    a = controls["ids"]
    common = [k for k in a.typed if all(r.outcomes[k] == a.outcomes[k]
                                       for series in (controls, candidates) for r in series.values())]

    def totals(keys):
        by_mode = {}
        for mode in MODES:
            left, right = (sum(series[mode].clocks[k][1] for k in keys) for series in (controls, candidates))
            by_mode[mode] = dict(control_ns=left, candidate_ns=right, ratio=ratio(left, right))
        gm = None
        if keys and earlier[0] != earlier[1]:
            gm = round(sqrt((by_mode["ids"]["control_ns"] * by_mode["http"]["control_ns"]) /
                            (by_mode["ids"]["candidate_ns"] * by_mode["http"]["candidate_ns"])), 8)
        return dict(n=len(keys), modes=by_mode, opposite_order_geomean=gm)

    return dict(first_modes=earlier, common=totals(common),
                active=totals([k for k in common if k in active]),
                outside=totals([k for k in common if k not in active]))


def report(runs, digests, policy=None):
    corpus.schedule(runs)
    refs, _ = corpus.reference_sets(None)
    control = {m: Sweep(runs[corpus.BASE.format(m)]) for m in MODES}
    observer = Sweep(runs[corpus.OBSERVER])
    requested = {m: f"full-crj1-{m}-{policy}" for m in MODES} if policy else {}
    candidates = {m: Sweep(runs[k]) for m, k in requested.items() if k in runs}
    selected = {s.tag: s for s in [*control.values(), observer, *candidates.values()]}
    require(not any(corpus.discrepancies({k: runs[k] for k in selected}, refs).values()), "answer or count drift")
    active = corpus.observer_report(runs[corpus.OBSERVER], refs["link_hdt"])["active"]
    sequence = sorted(selected, key=lambda k: runs[k]["utc_seconds"]["started"])
    result = dict(format="crj-order-v1", policy=policy, sequence=sequence,
                  packs_sha256={k: digests[k] for k in sequence},
                  sweeps={k: selected[k].profile(active) for k in sequence},
                  baseline_to_observer=paired(control["ids"], observer, active),
                  comparisons={m: paired(control[m], r, active) for m, r in candidates.items()},
                  pending=[k for k in requested.values() if k not in runs])
    if len(candidates) == len(MODES):
        result["order_sensitivity"] = crossover(control, candidates, active, sequence)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--policy", choices=POLICIES)
    p.add_argument("--complete", action="store_true")
    action = p.add_mutually_exclusive_group()
    action.add_argument("--verify", type=Path)
    action.add_argument("--rows", metavar="FULL_TAG")
    args = p.parse_args()
    runs, digests = corpus.load(args.folder)
    output = report(runs, digests, args.policy)
    if args.verify:
        require(args.verify.read_bytes() == encoded(output), "order report drift")
    elif args.rows:
        require(args.rows in output["sweeps"], "missing selected sweep")
        print("id", "status", "wall_ns", "typed_ns", "known_rows", "worker", "slot", "sampled_peak_bytes",
              "final_worker_peak_bytes", "after_restart", "reversed_after_restart", sep="\t")
        for row in Sweep(runs[args.rows]).ledger():
            print(*(x if x is not None else "" for x in row), sep="\t")
    else:
        sys.stdout.buffer.write(encoded(output))
    if args.complete and output["pending"]:
        raise SystemExit("incomplete policy comparison, see pending")


if __name__ == "__main__":
    main()
