"""Reproduce the exploratory sensitivity checks from the public spelling packet."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
from math import isclose, prod
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from packet import load
from next_cycle import verify as verify_proposed_order

ARMS = tuple("NFRHBPMS")
BLOCKS = tuple(range(8))
FOLDS = tuple((b, 7-b) for b in range(4))
MARGINS = (100, 105, 110, 125, 150, 200)
FOCUS = "review/ti/http/1"


def ratio(x, y):
    return (prod(x) / prod(y)) ** (1 / len(x))


def close(x, y):
    assert isclose(x, y, rel_tol=1e-12, abs_tol=1e-14), (x, y)


def percentile(seq, p):
    return sorted(seq)[(len(seq)*p-1)//100]


def signs(differences):
    counts = Counter((d > 0) - (d < 0) for d in differences)
    return counts[-1], counts[0], counts[1]


def forecast(x, b, c, train=BLOCKS):
    # 1 means trained inverse. Ties choose direct.
    return int(median(x[j, c][0] - x[j, c][1] for j in train if j not in (b, 7-b)) > 0)


def model(data, api, step, forms, cases, extra):
    values = {a: {(b, c): tuple(data[api, b, a, step, f+"-"+c] for f in forms)
                  for b in BLOCKS for c in cases} for a in ARMS}
    choices = {a: {k: forecast(x, *k) for k in x} for a, x in values.items()}
    if extra:
        for left, right in ("RF", "FR"):
            x = {k: (values[left][k][0], values[right][k][1]) for k in values["M"]}
            values[left+right] = x
            choices[left+right] = {k: forecast(x, *k) for k in x}
        # Fit both direction and spelling on the same six other blocks.
        costs = {k: (sum(values["RF"][k]), sum(values["FR"][k])) for k in values["M"]}
        use = {k: ("RF", "FR")[forecast(costs, *k)] for k in costs}
        values["trained"] = {k: values[a][k] for k, a in use.items()}
        choices["trained"] = {k: choices[a][k] for k, a in use.items()}
    return values, choices


def aggregates(x, cases, blocks=BLOCKS, choices=None):
    # If choices are not supplied, refit on retained blocks outside the held pair.
    def row(b, c):
        d, i = x[b, c]
        k = forecast(x, b, c, blocks) if choices is None else choices[b, c]
        return d, i, d+i, (d, i)[k], (i, d)[k]
    sums = [tuple(map(sum, zip(*(row(b, c) for c in cases), strict=True))) for b in blocks]
    return tuple(zip(*sums, strict=True))


def gate(m, n):
    """Exact product inequalities, before decimal presentation."""
    d, i, both, chosen, other = map(prod, m)
    k = len(m[0])
    band = 20**k * i <= 21**k * d and 20**k * d <= 21**k * i
    return band and both < prod(n[2]) and other * prod(n[3]) < chosen * prod(n[4])


def comparisons(x, n, own, stock):
    d, i = x
    return (
        (d, i),
        (x[1-own], x[own]),
        (d, n[0]),
        (i, n[1]),
        (d, n[stock]),
        (x[stock], n[stock]),
        (d+i, 2*n[stock]),
    )


def original(tables, group, source, values, choices):
    """Recompute each original marginal estimate and keep every sign, including ties."""
    names = ("direct", "held", "vs_stock", "primary_spelling", "stock_choice", "average_vs_choice")
    cases = source["cases"]
    n = values["N"]
    for a in ARMS:
        ref = source["arms"][a]
        assert ref["training"] == [[choices[a][b, c] for c in cases] for b in BLOCKS]
        per_block = []
        for b in BLOCKS:
            entries = [comparisons(values[a][b, c], n[b, c], choices[a][b, c], choices["N"][b, c])
                       for c in cases]
            d, h, left, right, primary, same, avg = zip(*entries, strict=True)
            per_block.append((d, h, left+right, primary, same, avg))
        for name, views in zip(names, zip(*per_block, strict=True), strict=True):
            raw = ref[name]
            x = [sum(u for u, _ in obs) for obs in views]
            y = [sum(v for _, v in obs) for obs in views]
            estimate = ratio(x, y)
            close(estimate, raw["r"])
            panel_medians = [median(u/v for u, v in col) for col in zip(*views, strict=True)]
            distribution = [min(panel_medians), median(panel_medians), max(panel_medians)]
            for actual, saved in zip(distribution, ("min", "median", "max"), strict=True):
                close(actual, raw[saved])
            high = sum(u > 1.5 for u in panel_medians)
            low = sum(u < 2/3 for u in panel_medians)
            assert (low, high) == (raw["below067"], raw["above150"])
            counts = [signs(u-v for u, v in obs) for obs in views]
            assert [c[2] for c in counts] == raw["liability"]
            omitted = []
            for fold, stored in zip(FOLDS, raw["omission"], strict=True):
                left = [x[b] for b in BLOCKS if b not in fold]
                right = [y[b] for b in BLOCKS if b not in fold]
                omitted.append(ratio(left, right))
                close(omitted[-1], stored)
            tables["margins"].append([group, a, name, sum(map(len, views)),
                                      *map(sum, zip(*counts, strict=True)), estimate,
                                      *distribution, low, high, *omitted])
    for a, b in combinations(ARMS, 2):
        diff = (values[a][k][f]-values[b][k][f] for k in n for f in (0, 1))
        tables["pairs"].append([group, a, b, 2*len(n), *signs(diff)])


def thresholds(tables, group, source, values, choices):
    """Use exact weak inequalities for the registered within-margin analysis."""
    n = values["N"]
    cases = source["cases"]
    for a, x in values.items():
        deadlines = source["arms"]["N"]["robustness"]["deadline_us"]
        for us in sorted(map(int, deadlines)):
            ns = 1000 * us
            hits = Counter(int(u > ns) + 2*int(v > ns) for u, v in x.values())
            totals = [hits[t] for t in range(4)]
            if a in ARMS:
                assert totals == source["arms"][a]["robustness"]["deadline_us"][str(us)]
            exact = [sum(v[t] == ns for v in x.values()) for t in (0, 1)]
            tables["deadlines"].append([group, a, us, len(x), *totals, *exact])
        by_fold = []
        for pair in FOLDS:
            obs = []
            for c in cases:
                hi = max(sum(x[b, c][f] for b in pair) for f in (0, 1))
                cost = sum(n[b, c][choices["N"][b, c]] for b in pair)
                obs.append((hi, cost))
            by_fold.append(obs)
        for skip in ("-", 0, 1, 2, 3):
            rows = [q for j, obs in enumerate(by_fold) if j != skip for q in obs]
            within = [sum(100*u <= p*v for u, v in rows) for p in MARGINS]
            ties = [sum(100*u == p*v for u, v in rows) for p in MARGINS]
            if a in ARMS:
                info = source["arms"][a]["robustness"]
                saved = info["full"] if skip == "-" else info["omitted"][skip]
                assert len(rows) == saved["n"]
                assert within == [saved["within"][str(p)] for p in MARGINS]
            tables["thresholds"].append([group, a, skip, len(rows), *within, *ties])


def arm_totals(tables, group, values, choices, cases):
    stats = {a: aggregates(x, cases, choices=choices[a]) for a, x in values.items()}
    n, m = stats["N"], stats["M"]
    for a, x in values.items():
        d, i, both, chosen, other = stats[a]
        deltas = (u-v for u, v in zip(m[2], both, strict=True))
        by_case = (median(sum(values["M"][b, c])-sum(x[b, c]) for b in BLOCKS) for c in cases)
        tables["arms"].append([group, a, ratio(d, i), ratio(other, chosen), ratio(both, n[2]),
                               ratio(both, [2*v for v in n[3]]), ratio(m[2], both),
                               *signs(deltas), *signs(by_case),
                               *(ratio(m[2], [2*q for q in col]) for col in (d, i, chosen))])
        if group == FOCUS:
            for b in BLOCKS:
                tables["blocks"].append([b, a, d[b], i[b], chosen[b], other[b], d[b]/i[b],
                                         other[b]/chosen[b], both[b]/n[2][b], m[2][b]/both[b]])
    return stats


def tails(tables, group, source, values):
    cases = source["cases"]
    for a, x in values.items():
        for t, form in enumerate(group.split("/")[1]):
            costs = [x[b, c][t] for b in BLOCKS for c in cases]
            diffs = [x[b, c][t]-values["N"][b, c][t] for b in BLOCKS for c in cases]
            def per(v, p):
                return [percentile([v[b, c][t] for c in cases], p) for b in BLOCKS]
            marginal = [ratio(per(x, p), per(values["N"], p)) for p in (50, 95, 99)]
            counts = signs(diffs)
            if a in ARMS:
                ref = source["arms"][a]["dist"][form]
                assert counts[2] == ref["slow"]
                for actual, stored in zip(marginal, ref["speed"][1:], strict=True):
                    close(actual, stored)
            tables["tails"].append([group, a, form, sum(costs),
                                    *(percentile(costs, p) for p in (50, 95, 99)),
                                    max(costs), sum(v > 1_000_000 for v in costs),
                                    *marginal, *counts])


def work(tables, group, cases, diagnostics):
    for a in (*ARMS[1:], "RF", "FR"):
        direct, inverse = group.split("/")[1]
        u = [diagnostics[a[0], direct+"-"+c] for c in cases]
        v = [diagnostics[a[-1], inverse+"-"+c] for c in cases]
        def totals(rows):
            events, seeks, edges, rounds, peak = zip(*rows, strict=True)
            return sum(events), sum(seeks), sum(edges), sum(rounds), max(peak)
        tables["work"].append([group, a, len(cases), *totals(u), *totals(v),
                              *signs(x[1]-y[1] for x, y in zip(u, v, strict=True))])


def partitions(cases, sessions, api):
    yield "all", "-", BLOCKS, cases
    for b in BLOCKS:
        yield "omit_block", b, [j for j in BLOCKS if j != b], cases
    for b, pair in enumerate(FOLDS):
        yield "omit_pair", b, [j for j in BLOCKS if j not in pair], cases
        yield "pair_only", b, pair, cases
    for k in cases:
        yield "omit_panel", k, BLOCKS, [c for c in cases if c != k]
    for k in sorted({c.split("-")[1] for c in cases}):
        yield "omit_transition", k, BLOCKS, [c for c in cases if c.split("-")[1] != k]
    pos = {(r["block"], r["arm"]): r["position"] for r in sessions if r["api"] == api}
    for b in (0, 1):
        yield "reversed", b, BLOCKS[4*b:4*b+4], cases
        yield "M_before_N", b, [j for j in BLOCKS if (pos[j, "M"] < pos[j, "N"]) == b], cases


def influence(tables, group, source, values, choices, sessions):
    cases = source["cases"]
    for kind, label, blocks, ids in partitions(cases, sessions, group.split("/")[2]):
        m, n = (aggregates(values[a], ids, blocks, choices[a]) for a in "MN")
        direct = ratio(m[0], m[1])
        held, stock = (ratio(x[4], x[3]) for x in (m, n))
        cost = ratio(m[2], n[2])
        if kind == "omit_pair":
            for k, v in (("direct", direct), ("held", held), ("vs_stock", cost)):
                close(v, source["arms"]["M"][k]["omission"][label])
        refit = ["-"] * 3
        if len(blocks) > 2:
            x, y = (aggregates(values[a], ids, blocks) for a in "MN")
            h, s = (ratio(z[4], z[3]) for z in (x, y))
            refit = [h, s, int(gate(x, y))]
        def total(a):
            return [sum(sum(values[a][b, c]) for c in ids) for b in blocks]
        tables["influence"].append([group, kind, label, "".join(map(str, blocks)), len(ids),
                                    direct, held, stock, cost, int(gate(m, n)), *refit,
                                    *(ratio(m[2], total(a)) for a in CONTROLS)])


def influence_limit(tables, x, d, i):
    """Find every clock whose isolated decrease could satisfy the upper signed limit."""
    eligible = []
    for b in BLOCKS:
        maximum = 21**8 * prod(i) // (20**8 * (prod(d) // d[b]))
        reduction = d[b] - maximum
        assert reduction > 0
        clocks = {case: pair[0] for (j, case), pair in x.items() if j == b}
        largest = max(clocks, key=clocks.get)
        # Durations must stay positive integers.
        candidates = [(b, c) for c, ns in clocks.items() if ns > reduction]
        eligible.extend(candidates)
        tables["decrease"].append([b, d[b], i[b], reduction, largest, clocks[largest], len(candidates)])
    assert eligible == [(7, "review-20-add")]
    return eligible[0]


def selector_pieces(tables, observed, cases, stock, focus, low, high):
    """Refit the spelling forecast on each constant-selection interval."""
    b, c = focus
    inverse = observed[focus][1]
    x = observed.copy()
    def inverse_at(j, ns):
        x[focus] = ns, inverse
        return forecast(x, j, c)
    # Once its difference exceeds all others the varying term can no longer
    # change the median. Each of the four decisions is monotone in this term.
    upper = inverse + max(abs(u-v) for (j, k), (u, v) in x.items() if k == c and j != b) + 1
    starts = {1}
    for j, _ in FOLDS:
        if inverse_at(j, 1) == inverse_at(j, upper):
            continue
        left, right = 1, upper
        while right-left > 1:
            mid = (left+right)//2
            if inverse_at(j, mid):
                right = mid
            else:
                left = mid
        starts.add(right)
    for start in sorted(starts):
        end = min((t-1 for t in starts if t > start), default=None)
        letters = "".join("DI"[inverse_at(j, start)] for j, _ in FOLDS)
        assert forecast(x, b, c) == 0
        m = aggregates(x, cases)
        # In the focal block the selected denominator includes this duration.
        # Other block sums are constant within the current selector interval.
        denom = prod(m[3]) // m[3][b] * prod(stock[4])
        floor = prod(m[4]) * prod(stock[3]) // denom + 1 - (m[3][b]-start)
        first = max(start, low, floor)
        last = high if end is None else min(end, high)
        span = [first, last] if first <= last else ["-", "-"]
        tables["selectors"].append([start, end or "-", letters, max(1, floor), *span])
        for ns in (start, end, first, last, first-1, last+1, observed[focus][0]):
            if ns is None or ns < start or (end is not None and ns > end):
                continue
            assert "".join("DI"[inverse_at(j, ns)] for j, _ in FOLDS) == letters
            assert gate(aggregates(x, cases), stock) == (first <= ns <= last)


def leverage(tables, values, choices, stats, cases):
    x = values["M"]
    d, i, both, chosen, _ = stats["M"]
    focus = influence_limit(tables, x, d, i)
    b, c = focus
    event = x[focus][0]
    assert b == 7 and choices["M"][focus] == 0
    base = d[b] - event
    lo = max(1, -(-(20**8 * prod(i)) // (21**8 * prod(d[:b]))) - base)
    hi = (21**8 * prod(i)) // (20**8 * prod(d[:b])) - base
    def ceiling(a):
        baseline = stats[a][2]
        return (prod(baseline) - 1) // prod(both[:b]) - (both[b] - event)
    tables["leverage"].append([c, event, d[b], i[b], chosen[b], event/d[b], event/both[b],
                               event/chosen[b], lo, hi, ceiling("N"), ceiling("P")])
    selector_pieces(tables, x, cases, stats["N"], focus, lo, min(hi, ceiling("N")))


def chronology(tables, sessions, data, streams):
    focus = "t-review-20-add"
    bins = defaultdict(list)
    for s, item in enumerate(sessions):
        api, b, arm = (item[k] for k in ("api", "block", "arm"))
        elapsed = 0
        for p in (0, 1):
            ix = api, b, arm, p
            keys = streams[ix]
            clocks = [data[*ix, k] for k in keys]
            medians = [median(data[api, t, arm, p, k] for t in BLOCKS if t != b) for k in keys]
            rel = [a/v for a, v in zip(clocks, medians, strict=True)]
            j = clocks.index(max(clocks))
            tables["sessions"].append([s, b, api, item["position"], arm, p, sum(clocks),
                                       median(rel), j, keys[j], clocks[j],
                                       *(sum(t > m*1_000_000 for t in clocks) for m in (1, 2, 5, 10))])
            for j, (k, ns) in enumerate(zip(keys, clocks, strict=True)):
                start = elapsed
                if api == "http":
                    bins[start // 5_000_000].append(ns)
                elapsed += ns
                if ns <= 1_000_000 and not (api == "http" and k == focus):
                    continue
                other = [data[api, b, a, p, k] for a in ARMS if a != arm]
                around = rel[max(j-8, 0):j] + rel[j+1:j+9]
                tables["events"].append([s, b, api, arm, p, j, k, start, ns, data[api, b, arm, 1-p, k],
                                         medians[j], rel[j], median(around), max(around),
                                         max(other), sum(v > 2_000_000 for v in other)])

    for start, lengths in sorted(bins.items()):
        tables["phase"].append([start*5, len(lengths), max(lengths),
                                *(sum(t > m*1_000_000 for t in lengths) for m in (1, 2, 5, 10))])
    assert sum(map(len, bins.values())) == 60672
    # Mirror-symmetric historical bins of 119,118,118,119 positions.
    hits = defaultdict(list)
    for b in BLOCKS:
        for j, k in enumerate(streams["http", b, "M", 1]):
            hits[k].append((j >= 119) + (j >= 237) + (j >= 355))
    for label, keys in [("all", list(hits)), ("primary_ti", [k for k in hits
                         if k.startswith(("t-review-", "i-review-"))])]:
        tables["coverage"].append([label, len(keys), sum(len(set(hits[k])) == 4 for k in keys),
                                   sum(set(hits[k]) == {1, 2} for k in keys),
                                   sum(sorted(hits[k]) == [0, 0, 1, 1, 2, 2, 3, 3] for k in keys)])


CONTROLS = ("P", "H", "RF", "trained", "F", "R", "B", "S", "FR")
HEADERS = {
    "arms": ("group arm signed held vs_N avg_vs_N_choice M_over_arm "
             "M_wins_blocks M_ties_blocks M_losses_blocks M_wins_panels M_ties_panels M_losses_panels "
             "M_avg_over_direct M_avg_over_inverse M_avg_over_choice"),
    "tails": ("group arm form sum_ns p50_ns p95_ns p99_ns max_ns gt1ms "
              "gm_p50_N gm_p95_N gm_p99_N faster ties slower"),
    "blocks": "block arm direct_ns inverse_ns selected_ns other_ns signed held vs_N M_over_arm",
    "influence": ("group slice tag blocks panels signed_M held_M held_N M_over_N "
                  "frozen_pass refit_M refit_N refit_pass " + " ".join("M_over_"+a for a in CONTROLS)),
    "sessions": ("session block api position arm pass sum_ns median_relative max_at "
                 "max_key max_ns gt1ms gt2ms gt5ms gt10ms"),
    "events": ("session block api arm pass at key prefix_ns ns other_pass_ns median_other_blocks_ns "
               "relative neighbor_median neighbor_max other_arms_max_ns other_arms_gt2ms"),
    "coverage": "population keys all_quarters middle_only balanced",
    "phase": "start_ms calls max_ns gt1ms gt2ms gt5ms gt10ms",
    "leverage": ("panel event_ns direct_ns inverse_ns selected_ns share_direct share_both "
                 "share_selected min_signed_ns max_signed_ns max_cost_N_ns max_cost_P_ns"),
    "decrease": ("block direct_ns inverse_ns required_decrease_ns largest_panel "
                 "largest_direct_ns eligible_calls"),
    "selectors": "from_ns to_ns choices min_held_ns pass_from_ns pass_to_ns",
    "margins": ("group arm term n lower ties higher ratio min_median median max_median "
                "below_two_thirds above_150 omit_07 omit_16 omit_25 omit_34"),
    "pairs": "group left right n left_faster ties left_slower",
    "deadlines": "group arm us n both inverse_only direct_only neither direct_exact inverse_exact",
    "thresholds": ("group arm omitted n " + " ".join(prefix + str(p) for prefix in ("within_", "at_")
                                                     for p in MARGINS)),
    "work": ("group arm panels D_events D_seeks D_edges D_rounds D_peak "
             "I_events I_seeks I_edges I_rounds I_peak D_fewer_seeks ties D_more_seeks"),
}


def replay(folder):
    grade, data, streams, diagnostic = load(folder)
    verify_proposed_order(grade["group"], set(streams["http", 0, "M", 1]))
    tables = {k: [v.split()] for k, v in HEADERS.items()}
    chronology(tables, grade["sessions"], data, streams)
    screens = []
    for group, source in sorted(grade["group"].items()):
        family, forms, api, step = group.split("/")
        cases = source["cases"]
        values, choices = model(data, api, int(step), forms, cases, family == "review")
        original(tables, group, source, values, choices)
        if api == "ids" and step == "0":
            work(tables, family+"/"+forms, cases, diagnostic)
        if family != "review":
            continue
        assert len(cases) == 37
        stats = arm_totals(tables, group, values, choices, cases)
        tails(tables, group, source, values)
        passed = gate(stats["M"], stats["N"])
        assert passed == source["passed"]
        if forms == "ti":
            screens.append(passed)
            thresholds(tables, group, source, values, choices)
            influence(tables, group, source, values, choices, grade["sessions"])
        if group == FOCUS:
            leverage(tables, values, choices, stats, cases)
    assert len(screens) == 4 and sum(screens) == 3 and all(screens) == grade["gate"]
    assert len(tables["pairs"]) == 1 + 36*28 and len(tables["margins"]) == 1 + 36*8*6
    pairs = tables["pairs"][1:]
    assert sum(row[3] for row in pairs) == 424704 and sum(row[5] for row in pairs) == 705
    for rows in tables.values():
        assert all(len(r) == len(rows[0]) for r in rows)
    return tables


def self_test(tables):
    def fixed(d, i, selected, other):
        return [(n,)*8 for n in (d, i, d+i, selected, other)]
    stock = fixed(24, 24, 16, 32)
    assert gate(fixed(21, 20, 20, 21), stock)
    assert gate(fixed(20, 21, 20, 21), stock)
    assert not gate(fixed(22, 20, 20, 22), stock)
    assert not gate(fixed(20, 22, 20, 22), stock)
    assert not gate(fixed(24, 24, 24, 24), stock)
    assert not gate(fixed(21, 21, 14, 28), stock)
    assert signs([-1, 0, 0, 1]) == (1, 2, 1)
    for pair in FOLDS:
        x = {(j, 0): (1, 1) for j in BLOCKS}
        for b in pair:
            x[b, 0] = (100, 1)
        assert all(forecast(x, b, 0) == 0 for b in pair)
        for j in BLOCKS:
            x[j, 0] = (1, 100) if j in pair else (2, 1)
        assert all(forecast(x, b, 0) == 1 for b in pair)
    assert percentile(range(1, 38), 99) == 37
    assert percentile(range(1, 297), 99) == 294
    # Check the last accepted integer and the next integer independently.
    rows = {row[1]: dict(zip(tables["blocks"][0], row, strict=True))
            for row in tables["blocks"][1:] if row[0] == 7}
    event = tables["leverage"][1][1]
    direct = [row[2] for row in tables["blocks"][1:] if row[1] == "M"]
    inverse = [row[3] for row in tables["blocks"][1:] if row[1] == "M"]
    def signed(ns):
        return prod(direct[:-1]) * (direct[-1]-event+ns) * 20**8 <= prod(inverse) * 21**8
    hi = tables["leverage"][1][-3]
    assert signed(hi) and not signed(hi+1)
    for arm, bound in zip("NP", tables["leverage"][1][-2:], strict=True):
        other = prod(row[2]+row[3] for row in tables["blocks"][1:] if row[1] == arm)
        prior = prod(a+b for a, b in zip(direct[:-1], inverse[:-1], strict=True))
        last = rows["M"]["direct_ns"] + rows["M"]["inverse_ns"] - event
        assert prior * (last+bound) < other <= prior * (last+bound+1)


def body(rows):
    def show(v):
        return format(v, ".9g") if isinstance(v, float) else str(v)
    return "".join("\t".join(map(show, row)) + "\n" for row in rows).encode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spelling", type=Path, default=ROOT.parent / "spelling",
                        help="sibling spelling packet directory")
    parser.add_argument("--self-test", action="store_true", help="also test boundaries and folds")
    parser.add_argument("--output", type=Path, help="save tables to a new directory")
    args = parser.parse_args()
    tables = replay(args.spelling)
    if args.self_test:
        self_test(tables)
    verified = {}
    for name, rows in tables.items():
        file = name + ".tsv"
        regenerated = body(rows)
        assert (ROOT / "tables" / file).read_bytes() == regenerated, file
        verified[file] = regenerated
        print(file, len(rows)-1)
    if args.output:
        args.output.mkdir()
        for file, data in verified.items():
            (args.output / file).write_bytes(data)
    print("121344 calls checked. Three of four primary cells pass. Joint criterion failed.")


if __name__ == "__main__":
    main()
