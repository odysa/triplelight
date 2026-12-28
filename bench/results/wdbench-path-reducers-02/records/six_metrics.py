"""Independent estimators for the balanced six-arm design."""

from collections import Counter, defaultdict
from itertools import product
from math import prod
from statistics import median

ARMS = ("main", "unset", "chain", "group", "power", "all")
CASES = ("paths/216", "c2rpqs/222", "paths/213", "multiple_bgps/677", "paths/10", "c2rpqs/117")
MODES = ("ids", "http")
OPS = dict(zip(CASES[:3], ("chain", "power", "group"), strict=True))
PASSES = {"diagnostic": ("diagnostic",), "timing": ("cold", "repeat")}
COMPARISONS = [("main", "all"), ("main", "unset"), ("unset", "all")]
COMPARISONS += [(x, y) for y in OPS.values() for x in ("unset", "main")]
COMPARISONS += [(x, "all") for x in OPS.values()]
GROUPS = {"targets": CASES[:3], "controls": CASES[3:], "full": CASES}
GROUPS.update({case: (case,) for case in CASES})
GROUPS.update({"omit " + case: tuple(q for q in OPS if q != case) for case in OPS})


def geometric(blocks):
    """Divide integer products before taking a root, with no rounded input ratios."""
    return (prod(b["control_ns"] for b in blocks) /
            prod(b["candidate_ns"] for b in blocks)) ** (1 / len(blocks))


def usable(row, sessions):
    s = sessions[row["slot"] - 1]
    return s["workers"] == 1 and s["status"] in ("complete", "flagged") and row["verified"]


def counts(rows):
    return dict(assigned=len(rows), issued=sum(r["attempted"] for r in rows),
                complete_bodies=sum(r["present"] for r in rows),
                observed_matches=sum(r["verified"] for r in rows),
                statuses=dict(Counter(r["status"] for r in rows)),
                references=dict(Counter(r["reference"] for r in rows)),
                historical=dict(Counter(r["historical"] for r in rows)))


def summary(sessions, calls, phase):
    timed = phase == "timing"
    passes, windows = [], []
    for mode, arm in product(MODES, ARMS):
        ss = [s for s in sessions if (s["mode"], s["arm"]) == (mode, arm)]
        rows = [q for q in calls if (q["mode"], q["arm"]) == (mode, arm)]
        for cache in PASSES[phase]:
            group = [q for q in rows if q["cache"] == cache]
            supported = [q for q in group if timed and usable(q, sessions)]
            durations = sorted(q["native_ns"] for q in supported)
            tails = {f"p{p}_ns": durations[(len(durations) * p - 1) // 100] if durations else None
                     for p in (50, 95, 99)}
            passes.append(dict(mode=mode, arm=arm, cache=cache, **counts(group),
                               clock_support=len(durations), **tails,
                               successful_native_ns=sum(durations) if durations else None,
                               successful_cpu_us=sum(q["cpu_us"] for q in supported) if durations else None))
        peaks = [s["peak_bytes"] for s in ss]
        covered = (timed and all(q["attempted"] for q in rows)
                   and all(s["status"] in ("complete", "flagged") and s["workers"] for s in ss))
        inner = sum(s["elapsed_ns"] for s in ss) if covered else None
        outer = sum(s["outer_ns"] for s in ss) if covered else None
        verified = sum(q["verified"] for q in rows)
        windows.append(dict(mode=mode, arm=arm, sessions=len(ss),
                            status=dict(Counter(s["status"] for s in ss)),
                            peaks=peaks, peak_bytes=max((x for x in peaks if x is not None), default=None), **counts(rows),
                            inner_ns=inner, outer_ns=outer,
                            inner_verified_qps=verified * 10**9 / inner if inner else None,
                            outer_verified_qps=verified * 10**9 / outer if outer else None))
    return dict(**counts(calls), healthy_sessions=sum(s["healthy"] for s in sessions),
                zero_clock=any(q["verified"] and q["native_ns"] == 0 for q in calls),
                pass_rates=passes, windows=windows)


def pairs(sessions, calls):
    index = {(r["mode"], r["cache"], r["block"], r["case"], r["arm"]): r for r in calls}
    orders = defaultdict(list)
    for row in sessions:
        orders[row["mode"], row["block"]].append(row["arm"])
    for (base, trial), mode, cache, block, case in product(
            COMPARISONS, MODES, PASSES["timing"], range(6), CASES):
        left = index[mode, cache, block, case, base]
        right = index[mode, cache, block, case, trial]
        order = orders[mode, block]
        i, j = order.index(base), order.index(trial)
        a, b = left["native_ns"], right["native_ns"]
        valid = usable(left, sessions) and usable(right, sessions)
        yield dict(mode=mode, cache=cache, block=block, case=case,
                   control=base, candidate=trial, query_position=left["ordinal"],
                   control_slot=left["slot"], candidate_slot=right["slot"],
                   control_position=i + 1, candidate_position=j + 1,
                   control_predecessor=order[i - 1] if i else None,
                   candidate_predecessor=order[j - 1] if j else None,
                   control_first=i < j, control_status=left["status"], candidate_status=right["status"],
                   control_verified=left["verified"], candidate_verified=right["verified"],
                   paired=valid, control_ns=a, candidate_ns=b,
                   candidate_minus_control_ns=b - a if valid else None,
                   slower_1_5=2 * b > 3 * a if valid else None, faster_1_5=2 * a > 3 * b if valid else None)


def block_stats(rows, cases):
    group = [r for r in rows if r["case"] in cases]
    a = b = None
    if all(r["paired"] and r["control_ns"] and r["candidate_ns"] for r in group):
        a = sum(r["control_ns"] for r in group)
        b = sum(r["candidate_ns"] for r in group)
    info = {k: rows[0][k] for k in ("block", "control_position", "candidate_position",
                                     "control_predecessor", "candidate_predecessor", "control_first")}
    return dict(**info, first_query=min(rows, key=lambda r: r["query_position"])["case"],
                assigned=len(group), paired=sum(r["paired"] for r in group),
                fast=sum(r["faster_1_5"] is True for r in group), slow=sum(r["slower_1_5"] is True for r in group),
                control_ns=a, candidate_ns=b, ratio=a / b if b else None)


def contrasts(all_pairs, accepted):
    index = defaultdict(lambda: [[] for _ in range(6)])
    for row in all_pairs:
        key = row["mode"], row["cache"], row["control"], row["candidate"]
        index[key][row["block"]].append(row)
    for (mode, cache, base, trial), groups in index.items():
        for scope, cases in GROUPS.items():
            blocks = [block_stats(g, cases) for g in groups]
            ratios = [b["ratio"] for b in blocks]
            record = dict(mode=mode, cache=cache, control=base, candidate=trial, scope=scope,
                       blocks=blocks, primary=(base, trial, scope) == ("main", "all", "targets"),
                       assigned_pairs=sum(b["assigned"] for b in blocks),
                       complete_pairs=sum(b["paired"] for b in blocks),
                       faster=sum(b["fast"] for b in blocks), slower=sum(b["slow"] for b in blocks))
            if accepted:
                wins = sum(b["control_ns"] > b["candidate_ns"] for b in blocks)
                ties = sum(b["control_ns"] == b["candidate_ns"] for b in blocks)
                record.update(wins=wins, ties=ties, losses=6-wins-ties,
                              geomean=geometric(blocks), median=median(ratios),
                              minimum=min(ratios), maximum=max(ratios),
                              omit=[geometric(blocks[:i] + blocks[i + 1:]) for i in range(6)],
                              control_earlier=geometric([b for b in blocks if b["control_first"]]),
                              candidate_earlier=geometric([b for b in blocks if not b["control_first"]]))
            yield record


def sensitivity(sessions, comparisons):
    """Bound multiplicative order effects, including cross-block predecessors."""
    exposure = defaultdict(list)
    previous = ("gate", "boundary")
    for i, session in enumerate(sessions):
        key = session["mode"], session["arm"]
        slot = i % 12 + 1
        exposure[key].append((slot, previous, (slot, previous)))
        previous = key
    for row in comparisons:
        if row["scope"] != "targets" or "geomean" not in row:
            continue
        left, right = [exposure[row["mode"], row[k]] for k in ("control", "candidate")]
        loss = []
        for i in range(3):
            a, b = [Counter(item[i] for item in group) for group in (left, right)]
            loss.append(6 - sum((a & b).values()))
        ratio = row["geomean"]
        bounds = []
        for label, n in zip(("slot", "predecessor", "separable", "joint"),
                            (loss[0], loss[1], loss[0] + loss[1], loss[2]), strict=True):
            threshold = max(ratio, 1 / ratio) ** (6 / n) if n else None
            result = dict(family=label, unmatched=n, threshold=threshold)
            for cap in (1.05, 1.10, 1.25, 1.50):
                factor = cap ** (n / 6)
                result[f"{cap:.2f}"] = [ratio / factor, ratio * factor]
            bounds.append(result)
        yield {**{k: row[k] for k in ("mode", "cache", "control", "candidate", "geomean")},
               "sensitivity": bounds}
