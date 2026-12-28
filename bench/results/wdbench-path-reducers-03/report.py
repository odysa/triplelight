"""Derive tables from accepted ledgers and the unchanged crossover scorer."""

from collections import Counter, defaultdict
from itertools import product
from math import isclose, prod

from freeze import ARMS, HISTORIES
from panel import ABBREV, MODES, P, R, X
from score import check


def tsv(rows):
    columns = tuple(rows[0])
    lines = ["\t".join(columns)]

    def show(key, x):
        if x is None:
            return "NA"
        if type(x) is bool:
            return str(int(x))
        if type(x) is float:
            return f"{x:.3f}" if key.startswith("mean_") else f"{x:.9f}"
        return str(x)

    for row in rows:
        check(tuple(row) == columns, "table schema")
        lines.append("\t".join(show(k, row[k]) for k in columns))
    return ("\n".join(lines) + "\n").encode("ascii")


def inventory(data):
    """Count each assignment exactly once, independently of any paired comparison."""
    counts = defaultdict(Counter)
    groups = defaultdict(list)
    for phase in ("diagnostic", "timing"):
        d = data[phase]
        gate = phase == "diagnostic"
        traces = iter(d["activation"])
        width = 4 if gate else 5
        for i, s in enumerate(d["sessions"]):
            calls = d["calls"][i * width:(i + 1) * width]
            primer = None if gate else calls[0]["case"]
            if not gate:
                groups[s["mode"], primer, s["arm"]].append((s, calls))
            for j, q in enumerate(calls, 1):
                role = "gate" if gate else "primer" if j == 1 else "first" if j <= 3 else "repeat"
                key = (phase, q["mode"], q["arm"], ABBREV.get(primer), j, role, ABBREV[q["case"]])
                counts[key].update(
                    assigned=1, attempted=q["attempted"], present=q["present"],
                    ok=q["status"] == "ok", matched=q["reference"] == "match",
                    agreed=q["historical"] == "agree", healthy=q["session_healthy"],
                    unissued=q["status"] == "unissued", failed=q["attempted"] and not q["verified"],
                    admissions=len(next(traces)["events"]) if gate else 0,
                )
    columns = ("phase", "mode", "arm", "primer", "position", "role", "case")
    rows = [dict(zip(columns, k, strict=True), **v) for k, v in sorted(counts.items())]
    for row in rows:
        if row["phase"] == "timing":
            row["admissions"] = None
    check(len(rows) == 84 and sum(r["assigned"] for r in rows) == 384, "coverage")
    return rows, groups


def summaries(blocks):
    """First-probe screens use candidate over unset, unlike the within-primer score."""
    check([b["block"] for b in blocks] == list(range(6)), "screen blocks")

    def estimate(omit):
        kept = [b for b in blocks if b["block"] != omit]
        n = len(kept)
        p, u, r, v = (prod(b[key + "_ns"] for b in kept)
                      for key in ("P_all", "P_unset", "R_all", "R_unset"))
        num, den = p * v, u * r
        dp = sum(b["P_all_ns"] - b["P_unset_ns"] for b in kept)
        dr = sum(b["R_all_ns"] - b["R_unset_ns"] for b in kept)
        row = dict(omitted_block=omit, n=n, P_A_over_U=(p / u) ** (1 / n),
                   R_A_over_U=(r / v) ** (1 / n), interaction=(num / den) ** (1 / n),
                   mean_P_delta_ns=dp / n, mean_R_delta_ns=dr / n,
                   mean_delta_change_ns=(dp - dr) / n, interaction_above_one=num > den)
        return row, (num, den, dp, dr)

    full, (num, den, dp, dr) = estimate(None)
    drops = [estimate(i)[0] for i in range(6)]
    robust = all(r["interaction_above_one"] for r in drops)
    p, r = dp >= 6_000_000, dr >= 6_000_000
    above = num * 4**6 > den * 5**6
    flags = dict(interaction_above_1_25=above, P_mean_loss_at_least_1ms=p,
                 R_mean_loss_at_least_1ms=r, all_omissions_above_one=robust,
                 history_screen=robust and above and p, both_primers_screen=p and r)
    full.update(flags)
    for row in drops:
        row.update(dict.fromkeys(flags))
    return [full, *drops]


def probes(score, index):
    interactions, within, screens = [], [], []
    for r in score["comparisons"]:
        mode = r["mode"]
        position = (2 if r["case"] == X else 3) + 2 * (r["cache"] == "repeat")
        keys = dict(mode=mode, candidate=r["candidate"], case=ABBREV[r["case"]],
                    position=position, primary=r["primary"])
        for b in r["blocks"]:
            for h in ("P", "R"):
                q = index[mode, h, r["candidate"], b["block"], position]
                for label, field in (("unset", "unset"), (r["candidate"], "candidate")):
                    for suffix in ("ns", "slot"):
                        check(b[f"{h}_{label}_{suffix}"] == q[f"{field}_{suffix}"], "pair clocks")
                check(b[f"{h}_delta_ns"] == q["delta_ns"], "pair delta")
        interactions.append(dict(**keys, blocks=len(r["blocks"]), interaction=r["interaction"],
                                 above_one=r["above_one"], ties=r["ties"], below_one=r["below_one"],
                                 omit_min=r["omit_range"][0], omit_max=r["omit_range"][1],
                                 mean_delta_change_ns=r["mean_delta_change_ns"]))
        for h in HISTORIES:
            w = r["within_primer"][h]
            within.append(dict(**keys, primer=ABBREV[h], n=w["n"],
                               **{"U_over_candidate_" + k: v for k, v in w["ratios"].items()},
                               U_first=w["baseline_first"], candidate_first=w["candidate_first"],
                               wins=w["wins"], losses=w["losses"], ties=w["ties"],
                               slower_gt_1_5=w["slower_gt_1_5"], mean_delta_ns=w["mean_delta_ns"],
                               omit_min=w["omit_range"][0], omit_max=w["omit_range"][1]))
        if r["primary"]:
            rows = summaries(r["blocks"])
            for summary, frozen in (
                (rows[0]["interaction"], r["interaction"]),
                (rows[0]["mean_delta_change_ns"], r["mean_delta_change_ns"]),
                (min(x["interaction"] for x in rows[1:]), r["omit_range"][0]),
                (max(x["interaction"] for x in rows[1:]), r["omit_range"][1]),
                (1 / rows[0]["P_A_over_U"], r["within_primer"][P]["ratios"]["native_ns"]),
                (1 / rows[0]["R_A_over_U"], r["within_primer"][R]["ratios"]["native_ns"]),
            ):
                check(isclose(summary, frozen, rel_tol=1e-12), "screen reconciliation")
            screens.extend(dict(mode=mode, **row) for row in rows)
    check((len(interactions), len(within), len(screens)) == (16, 32, 14), "probe tables")
    return dict(interactions=interactions, within=within, screens=screens)


def durations(session, calls):
    primer = calls[0]
    return dict(primer_native_ns=primer["native_ns"], primer_wall_ns=primer["wall_ns"],
                primer_cpu_us=primer["cpu_us"], probes_native_ns=sum(q["native_ns"] for q in calls[1:]),
                five_native_ns=sum(q["native_ns"] for q in calls), five_wall_ns=sum(q["wall_ns"] for q in calls),
                five_cpu_us=sum(q["cpu_us"] for q in calls), startup_ns=session["startup_ns"],
                elapsed_ns=session["elapsed_ns"], outer_ns=session["outer_ns"])


def posthoc(base, candidate, key):
    u, c = ([r[key] for r in series] for series in (base, candidate))
    pairs = list(zip(u, c, strict=True))
    check(len(pairs) == 6 and min(u + c) > 0, "post hoc inputs")
    return dict(quantity=key, blocks=6, unset_sum_ns=sum(u), candidate_sum_ns=sum(c),
                U_over_candidate_total=sum(u) / sum(c),
                U_over_candidate_geomean=(prod(u) / prod(c)) ** (1 / 6),
                mean_delta_ns=(sum(c) - sum(u)) / 6,
                losses=sum(x < y for x, y in pairs), ties=sum(x == y for x, y in pairs),
                slower_gt_1_5=sum(2*y > 3*x for x, y in pairs))


def tables(data, score):
    coverage, groups = inventory(data)
    primer_totals = {(r["mode"], r["primer"], r["arm"]): r for r in score["primer_totals"]}
    index, sessions, costs = {}, [], []
    for mode, h, arm in product(MODES, HISTORIES, ARMS):
        key = mode, h, arm
        rows = groups[key]
        check([s["block"] for s, _ in rows] == list(range(6)), "session blocks")
        values = [durations(s, q) for s, q in rows]
        totals = {k: sum(v[k] for v in values) for k in values[0]}
        for k in ("native_ns", "wall_ns", "cpu_us"):
            check(primer_totals[key][k] == totals["primer_" + k], "primer budget")
        n = sum(len(q) for _, q in rows)
        sessions.append(dict(mode=mode, primer=ABBREV[h], arm=arm, sessions=len(rows), calls=n,
                             **totals, peak_bytes=max(s["peak_bytes"] for s, _ in rows),
                             verified_per_s=n * 1e9 / totals["outer_ns"]))
        if arm == "unset":
            continue
        base = groups[mode, h, "unset"]
        baseline = [durations(s, q) for s, q in base]
        labels = dict(mode=mode, primer=ABBREV[h], candidate=arm)
        for k in ("primer_native_ns", "probes_native_ns", "five_native_ns", "outer_ns"):
            costs.append(dict(**labels, **posthoc(baseline, values, k)))
        for (s, u), (t, c) in zip(base, rows, strict=True):
            for j, (x, y) in enumerate(zip(u, c, strict=True), 1):
                a, b = x["native_ns"], y["native_ns"]
                index[mode, ABBREV[h], arm, s["block"], j] = dict(
                    **labels, block=s["block"], position=j, case=ABBREV[x["case"]],
                    unset_slot=s["slot"], candidate_slot=t["slot"], unset_ns=a, candidate_ns=b,
                    delta_ns=b - a, loss=b > a, tie=b == a, slower_gt_1_5=2*b > 3*a)
    check((len(index), len(sessions), len(costs)) == (240, 12, 32), "cost tables")
    rows = dict(coverage=coverage, pairs=list(index.values()), sessions=sessions, posthoc=costs,
                **probes(score, index))
    return {name: tsv(values) for name, values in rows.items()}
