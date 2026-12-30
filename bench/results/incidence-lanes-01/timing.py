"""Reconstruct all clock contrasts from the worker receipts, including ties and losses."""
from itertools import combinations
from math import ceil

from records import CLOCKS, HEAVY, heavy, need, tsv


def median(values):
    """Exact midpoint in nanoseconds, retaining the sign of a half tick."""
    v = sorted(values)
    n = len(v)
    twice = v[(n-1)//2]+v[n//2]
    if twice % 2 == 0:
        return twice//2
    return ("-" if twice < 0 else "")+str(abs(twice)//2)+".5"


def nearest(values):
    v = sorted(values)
    return [v[ceil(len(v)*k/100)-1] for k in (50, 95, 99)]


def official(f):
    yield "all"
    yield "large" if f.n >= 1_000_000 else "smaller"
    yield "simple_joint" if 4*f.g > f.n else "simple_guard"
    yield "heavy" if heavy(f) else "other"
    yield "few_labels" if 4*f.g <= f.n else "many_labels" if 10*f.g >= 9*f.n else "mixed"
    if heavy(f):
        yield "predicate_"+str(f.predicate)


def cohorts(frames, staged):
    original, disjoint = {}, {}
    for i, (f, active) in enumerate(zip(frames, staged, strict=True)):
        for group in official(f):
            original.setdefault(group, []).append(i)
        if heavy(f):
            need(active, "heavy shortcut")
            name = str(f.predicate)
        else:
            name = "remaining_active" if active else "shortcut"
        disjoint.setdefault(name, []).append(i)
    need(len(disjoint) == 4 and len(original['heavy']) == 2 and len(original["other"]) == 4337,
         "cohort coverage")
    return original, disjoint


def verify_clock(reported, frames, a, b, groups):
    need(set(reported) == groups.keys() | {"largest_losses"}, "reported groups")
    for key, indices in groups.items():
        x, y = ([arm.ns[i] for i in indices] for arm in (a, b))
        d = [r-l for l, r in zip(x, y, strict=True)]
        counts = dict(n=sum(frames[i].n for i in indices), predicates=len(indices),
                      baseline_ns=sum(x), candidate_ns=sum(y), delta_ns=sum(d),
                      losses=sum(v > 0 for v in d), ties=d.count(0), wins=sum(v < 0 for v in d),
                      saved_ns=-sum(v for v in d if v < 0), added_ns=sum(v for v in d if v > 0))
        for tag, values in [('baseline', x), ('candidate', y), ('delta', d)]:
            for pct, quantile in zip((50, 95, 99), nearest(values), strict=True):
                counts[f"{tag}_p{pct}_ns"] = quantile
        if key == 'all':
            edges = counts['n']
            counts.update(baseline_pass_ns=a.duration, candidate_pass_ns=b.duration,
                          delta_pass_ns=b.duration-a.duration,
                          baseline_rows_per_s=edges*10**9//a.duration,
                          candidate_rows_per_s=edges*10**9//b.duration)
        need(counts == reported[key], "clock totals or quantiles "+key)


PAIR = ("stage", "pair", "baseline", "candidate")
COLUMNS = {
    "passes": PAIR+("leg", "pass", "baseline_pass_ns", "candidate_pass_ns", "delta_pass_ns",
                    "baseline_kernel_ns", "candidate_kernel_ns", "delta_kernel_ns",
                    "faster", "ties", "slower", "added_ns", "saved_ns", "paired_p50_ns",
                    "paired_p95_ns", "paired_p99_ns", "baseline_rows_s", "candidate_rows_s"),
    "pairs": PAIR+("both_faster_of_four", "kernel_faster_of_four", "pass_faster_of_four",
                   "baseline_pass_ns", "candidate_pass_ns", "pass_reduction_pct",
                   "baseline_kernel_ns", "candidate_kernel_ns", "kernel_delta_ns",
                   "gross_added_ns", "gross_saved_ns", "faster", "ties", "slower",
                   "slower_never", "slower_once", "slower_twice", "slower_thrice", "slower_every_time"),
    "medians": PAIR+("baseline_pass_ns", "candidate_pass_ns", "paired_pass_delta_ns",
                     "baseline_kernel_ns", "candidate_kernel_ns", "paired_kernel_delta_ns",
                     "min_paired_pass_delta_ns", "max_paired_pass_delta_ns"),
    "cohorts": PAIR+("group", "predicates", "edges_per_pass", "baseline_ns", "candidate_ns",
                     "delta_ns", "median_paired_sum_delta_ns", "win_positions",
                     "gross_added_ns", "gross_saved_ns", "faster", "ties", "slower",
                     "slower_all_four", "median_frame_four_pass_delta_ns"),
    "largest": PAIR+("leg", "pass", "predicate", "edges", "baseline_ns", "candidate_ns", "added_ns"),
}


def cohort_line(indices, frames, left, right, deltas):
    per_frame = [sum(d[i] for d in deltas) for i in indices]
    changes = [sum(d[i] for i in indices) for d in deltas]
    losses = [d[i] for d in deltas for i in indices]
    old = sum(x.ns[i] for i in indices for x in left)
    new = sum(x.ns[i] for i in indices for x in right)
    need(new-old == sum(losses) == sum(per_frame) == sum(changes), "disjoint change totals")
    return (len(indices), sum(frames[i].n for i in indices), old, new, new-old, median(changes),
            sum(v < 0 for v in changes), sum(v for v in losses if v > 0), -sum(v for v in losses if v < 0),
            sum(v < 0 for v in losses), losses.count(0), sum(v > 0 for v in losses),
            sum(all(d[i] > 0 for d in deltas) for i in indices), median(per_frame))


def analyze(stage, frames, staged, clocks, tables):
    groups, partition = cohorts(frames, staged)
    registered = stage.report["results"]
    losses = [("pair", "leg", "pass", "predicate", "baseline_ns", "candidate_ns", "added_ns")]
    pairs = list(combinations(CLOCKS[stage.name], 2))
    need(len(registered) == len(pairs), "pair coverage")
    for pair, (base, alt) in enumerate(pairs):
        meta = (stage.name, pair, base, alt)
        report = registered[alt+"_vs_"+base]
        need((report["pair"], report["baseline"], report["candidate"]) == meta[1:], "pair identity")
        left, right, deltas = [], [], []
        for leg in (0, 1):
            for k, position in enumerate(("first", "repeat")):
                a, b = (clocks[f"leg{leg}-{arm}", k] for arm in (base, alt))
                left.append(a)
                right.append(b)
                d = [y-x for x, y in zip(a.ns, b.ns, strict=True)]
                deltas.append(d)
                observed = report[f"leg{leg}/"+position]
                verify_clock(observed, frames, a, b, groups)
                slow = []
                for i, delta in enumerate(d):
                    if delta > 0:
                        f = frames[i]
                        losses.append((pair, leg, k, f.predicate, a.ns[i], b.ns[i], delta))
                        slow.append((delta, f.predicate, a.ns[i], b.ns[i], f))
                worst = []
                for delta, p, old, new, f in sorted(slow, reverse=True)[:12]:
                    worst.append(dict(added_ns=delta, predicate=p, baseline_ns=old, candidate_ns=new,
                                      n=f.n, g=f.g, b=f.b))
                    tables["largest"].append(meta+(leg, position, p, f.n, old, new, delta))
                need(worst == observed["largest_losses"], "largest losses")
                t = observed["all"]
                tables["passes"].append(meta+(leg, position, a.duration, b.duration, b.duration-a.duration,
                                             sum(a.ns), sum(b.ns), sum(d), t["wins"], t["ties"], t["losses"],
                                             t["added_ns"], t["saved_ns"], *nearest(d),
                                             t["baseline_rows_per_s"], t["candidate_rows_per_s"]))
        a_pass, b_pass = ([x.duration for x in side] for side in (left, right))
        a_k, b_k = ([sum(x.ns) for x in side] for side in (left, right))
        pass_d = [b-a for a, b in zip(a_pass, b_pass, strict=True)]
        kernel_d = [sum(d) for d in deltas]
        win_both = sum(max(x, y) < 0 for x, y in zip(pass_d, kernel_d, strict=True))
        wins = (win_both, sum(v < 0 for v in kernel_d), sum(v < 0 for v in pass_d))
        need(wins == (report["pass_and_kernel_wins_of_four"], report["kernel_wins"], report["pass_wins"]),
             "win criteria")
        recurrence = [sum(x > 0 for x in row) for row in zip(*deltas, strict=True)]
        flat = [x for d in deltas for x in d]
        tables["pairs"].append(meta+(*wins, sum(a_pass), sum(b_pass),
            f"{100*(sum(a_pass)-sum(b_pass))/sum(a_pass):.6f}", sum(a_k), sum(b_k), sum(kernel_d),
            sum(v for v in flat if v > 0), -sum(v for v in flat if v < 0), sum(v < 0 for v in flat),
            flat.count(0), sum(recurrence), *(recurrence.count(k) for k in range(5))))
        tables["medians"].append(meta+(median(a_pass), median(b_pass), median(pass_d),
                                       median(a_k), median(b_k), median(kernel_d), min(pass_d), max(pass_d)))
        for name in [*map(str, HEAVY), "remaining_active", "shortcut", "heavy", "other",
                     "simple_joint", "simple_guard", "all"]:
            indices = partition[name] if name in partition else groups[name]
            tables["cohorts"].append(meta+(name, *cohort_line(indices, frames, left, right, deltas)))
    need(tsv(losses) == stage.table("losses"), "complete ordered timing loss ledger")
    return len(losses)-1
