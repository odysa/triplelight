#!/usr/bin/env python3
"""Keep all attempts in the denominator and separate charged exchanges from whole-job time."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

import corpus
import corpus_order as order
from corpus_pack import POLICIES, digest, encoded, require, wd

HORIZON = wd.LIMITS["timeout_s"] * order.SECOND
DEADLINES = (1, 10, 100, 1_000, 10_000, 60_000)


def bounds(typed_walls, followers, budget, horizon):
    """Sharp count and integrated-count bounds when only restart followers may absorb extra time."""
    require(budget >= 0 and horizon >= 0, "invalid overhead or horizon")
    accepted = {k: horizon - w for k, w in typed_walls.items() if w <= horizon}
    mutable = sorted(slack for k, slack in accepted.items() if k in followers)
    remaining = budget
    minimum = len(accepted)
    for slack in mutable:
        if slack >= remaining:
            break
        remaining -= slack + 1
        minimum -= 1
    area = sum(accepted.values())
    return dict(typed_by_deadline=[minimum, len(accepted)],
                integrated_typed_ns=[area - min(budget, sum(mutable)), area])


def difference(left, right):
    """Range of treatment minus control under independent overhead allocations."""
    return {key: [right[key][0] - left[key][1], right[key][1] - left[key][0]] for key in left}


def distribution(left, right, n):
    """Compute exact extrema and directed integrals of the empirical completion-count gap."""
    changes = Counter(right.values())
    changes.subtract(left.values())
    value = previous = positive = negative = 0
    minimum = maximum = (0, 0)
    for t, count in sorted(changes.items()):
        if t > HORIZON:
            break
        duration = t - previous
        positive += max(value, 0) * duration
        negative += min(value, 0) * duration
        previous = t
        value += count
        if value < minimum[0]:
            minimum = (value, t)
        if value > maximum[0]:
            maximum = (value, t)
    positive += max(value, 0) * (HORIZON - previous)
    negative += min(value, 0) * (HORIZON - previous)
    require(n > 0 and max(len(left), len(right)) <= n, "invalid denominator")
    return dict(min_gap_and_first_ns=minimum, max_gap_and_first_ns=maximum,
                positive_area_ns=positive, negative_area_ns=negative,
                mean_restricted_wait_delta_ns=round(-(positive + negative) / n, 3))


def walls(sweep, keys):
    return {k: sweep.clocks[k][0] for k in keys if sweep.states[k] == "ok"}


def restricted(sweep, key):
    return min(HORIZON, sweep.clocks[key][0]) if sweep.states[key] == "ok" else HORIZON


def compare(control, candidate, keys):
    left, right = (walls(s, keys) for s in (control, candidate))
    horizons, transitions = {}, defaultdict(Counter)
    for ms in DEADLINES:
        t = ms * 1_000_000
        a, b = (bounds(values, s.following, s.residual + order.SECOND, t)
                for values, s in ((left, control), (right, candidate)))
        x, y = ({k for k, w in values.items() if w <= t} for values in (left, right))
        horizons[str(ms)] = dict(control=a, candidate=b, delta=difference(a, b),
                                 entered=len(y - x), left=len(x - y))
    for k in keys:
        transition = control.states[k] + "->" + candidate.states[k]
        change = candidate.clocks[k][0] - control.clocks[k][0]
        wait = restricted(candidate, k) - restricted(control, k)
        transitions[transition].update(n=1, wall_delta_ns=change, restricted_wait_delta_ns=wait,
                                       wall_faster=int(change < 0), wall_slower=int(change > 0), wall_tied=int(not change))
    gap = distribution(left, right, len(keys))
    charge = sum(v["restricted_wait_delta_ns"] for v in transitions.values())
    require(charge == -gap["positive_area_ns"] - gap["negative_area_ns"], "integral disagreement")
    return dict(attempts=len(keys), control_typed=len(left), candidate_typed=len(right), deadlines_ms=horizons,
                transitions=transitions, restricted_wait_delta_ns=charge, gap=gap,
                exchange_delta_ns=sum(v["wall_delta_ns"] for v in transitions.values()))


def reconcile(control, candidate, active):
    require(control.keys == candidate.keys and control.mode == candidate.mode, "coverage order drift")
    keys = control.keys
    require(set(active) < set(keys) and len(set(active)) == len(active), "ambiguous selection")
    joined = compare(control, candidate, keys)
    selected = compare(control, candidate, active)
    outside = compare(control, candidate, [k for k in keys if k not in active])
    for k in ("exchange_delta_ns", "restricted_wait_delta_ns", "attempts"):
        require(joined[k] == selected[k] + outside[k], "nonadditive strata")
    residual = candidate.residual - control.residual
    job = (candidate.seconds - control.seconds) * order.SECOND
    require(job == joined["exchange_delta_ns"] + residual, "job reconciliation")
    return dict(job_delta_ns=job, residual_delta_ns=residual, all=joined, active=selected, outside=outside)


def baseline(sweep, keys):
    times = walls(sweep, keys)
    deadlines = {str(ms): bounds(times, sweep.following, sweep.residual + order.SECOND, ms * 1_000_000)
                 for ms in DEADLINES}
    lo, hi = deadlines[str(HORIZON // 1_000_000)]["integrated_typed_ns"]
    return dict(attempts=len(keys), typed=len(times), deadlines_ms=deadlines,
                mean_restricted_wait_ns=[round(HORIZON - x / len(keys), 3) for x in (hi, lo)])


def report(runs, digests, policy=None):
    # Replay the full typed, count, boot, schedule and launch gates first.
    verified = order.report(runs, digests, policy)
    active = [k for k, batches in runs[corpus.OBSERVER]["observations"].items() if any(b["eligible"] for b in batches)]
    if policy is None:
        controls = {}
        for mode in order.MODES:
            sweep = order.Sweep(runs[corpus.BASE.format(mode)])
            controls[mode] = dict(all=baseline(sweep, sweep.keys), active=baseline(sweep, active),
                                  outside=baseline(sweep, [k for k in sweep.keys if k not in active]))
        return dict(format="crj-completion-controls-v1", horizon_ns=HORIZON, active=active,
                    packs_sha256=verified["packs_sha256"], controls=controls)
    paired = {}
    for mode, pair in verified["comparisons"].items():
        left, right = (order.Sweep(runs[pair[role]]) for role in ("control", "candidate"))
        paired[mode] = reconcile(left, right, active)
    require(paired, "no verified candidates")
    result = dict(format="crj-completion-v1", policy=policy, horizon_ns=HORIZON, active=active,
                  packs_sha256=verified["packs_sha256"], comparisons=paired, pending=verified["pending"])
    result["ledger_tsv_sha256"] = {m: digest(tsv(runs, result, m)) for m in paired}
    return result


def ledger(runs, result, mode):
    left = order.Sweep(runs[corpus.BASE.format(mode)])
    right = order.Sweep(runs[f"full-crj1-{mode}-{result['policy']}"])
    fields = ("status", "wall_ns", "typed_ns", "known_rows", "worker", "slot", "sampled_peak_bytes",
              "final_worker_peak_bytes", "after_restart", "reversed_after_restart")
    yield ["id", "active", *(f"{name}_{k}" for name in ("control", "candidate") for k in fields),
           "wall_delta_ns", "matched_typed_delta_ns", "restricted_wait_delta_ns"]
    for a, b in zip(left.ledger(), right.ledger(), strict=True):
        k = a[0]
        require(k == b[0], "ledger order")
        match = left.states[k] == "ok" and left.outcomes[k] == right.outcomes[k]
        yield [k, int(k in result["active"]), *a[1:], *b[1:], b[2] - a[2], b[3] - a[3] if match else None,
               restricted(right, k) - restricted(left, k)]


def tsv(runs, result, mode):
    rows = list(ledger(runs, result, mode))
    require(len(rows) == 1 + result["comparisons"][mode]["all"]["attempts"], "incomplete outcome ledger")
    return "".join("\t".join(str(x) if x is not None else "" for x in row) + "\n" for row in rows).encode()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--policy", choices=POLICIES)
    p.add_argument("--complete", action="store_true")
    action = p.add_mutually_exclusive_group()
    action.add_argument("--verify", type=Path)
    action.add_argument("--rows", choices=order.MODES)
    args = p.parse_args()
    require(args.policy or not (args.rows or args.complete), "choose a policy for candidate checks")
    runs, digests = corpus.load(args.folder)
    result = report(runs, digests, args.policy)
    if args.verify:
        require(args.verify.read_bytes() == encoded(result), "completion report drift")
    elif args.rows:
        require(args.rows in result["comparisons"], "missing candidate")
        sys.stdout.buffer.write(tsv(runs, result, args.rows))
    else:
        sys.stdout.buffer.write(encoded(result))
    if args.complete and result["pending"]:
        raise SystemExit("incomplete policy comparison")


if __name__ == "__main__":
    main()
