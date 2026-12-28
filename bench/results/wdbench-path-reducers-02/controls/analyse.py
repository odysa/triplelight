"""Matched control audit. Only reads the pinned, projected public packet."""

from collections import Counter
from csv import DictWriter
from fractions import Fraction
from itertools import product
from math import prod
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from panel import (
    B,
    P,
    R,
    X,
    CONTROLS,
    MODES,
    PAIRS,
    PASSES,
    PRIMARY,
    SOURCE,
    check_packet,
    controls,
    packet,
)

CLOCKS = ("native_ns", "wall_ns", "cpu_us")


def save(path, rows):
    with path.open("x", newline="") as f:
        writer = DictWriter(f, list(rows[0]), delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            assert row.keys() == rows[0].keys()
            writer.writerow(
                {k: (format(v, ".9f") if isinstance(v, float) else v) for k, v in row.items()}
            )


def geo(rows, clock="native_ns"):
    if not rows:
        return "NA"
    left = prod(r["baseline_" + clock] for r in rows)
    right = prod(r["candidate_" + clock] for r in rows)
    if not (left and right):
        return "NA"
    return (left / right) ** (1 / len(rows))


def match(lookup, mode, cache, block, case, base, trial):
    a, b = [lookup[mode, cache, block, case, arm] for arm in (base, trial)]
    for k in ("ordinal", "in_process", "order", "prefix", "targets"):
        assert a[k] == b[k]
    row = dict(
        mode=mode,
        cache=cache,
        block=block,
        case=case,
        baseline=base,
        candidate=trial,
        ordinal=a["ordinal"],
        order=a["order"],
        prefix=a["prefix"],
        targets=a["targets"],
        baseline_first=a["slot"] < b["slot"],
    )
    for name, r in (("baseline", a), ("candidate", b)):
        row.update(
            {
                name + "_" + k: r[k]
                for k in (
                    "slot",
                    "arm_position",
                    "block_slot",
                    "prior_session",
                    "prior_native_ns",
                    "prior_peak_bytes",
                    *CLOCKS,
                )
            }
        )
    for k in CLOCKS:
        row["delta_" + k] = b[k] - a[k]
    x, y = a["native_ns"], b["native_ns"]
    row.update(
        ratio=x / y,
        slower=int(y > x),
        tie=int(y == x),
        faster_gt_1_5=int(2 * x > 3 * y),
        slower_gt_1_5=int(2 * y > 3 * x),
    )
    return row


def summarize(rows):
    """One row per block. Count repeated calls only in explicit call-level fields."""
    earlier = [x for x in rows if x["baseline_first"]]
    later = [x for x in rows if not x["baseline_first"]]
    assert len({x["block"] for x in rows}) == len(rows)
    result = dict(
        n=len(rows),
        blocks=",".join(str(x["block"]) for x in rows) or "-",
        earlier_n=len(earlier),
        later_n=len(later),
        baseline_first=geo(earlier),
        candidate_first=geo(later),
        wins=sum(x["delta_native_ns"] < 0 for x in rows),
        ties=sum(x["delta_native_ns"] == 0 for x in rows),
        losses=sum(x["delta_native_ns"] > 0 for x in rows),
        calls=sum(x.get("calls", 1) for x in rows),
        slower_calls=sum(x["slower"] for x in rows),
        faster_gt_1_5=sum(x["faster_gt_1_5"] for x in rows),
        slower_gt_1_5=sum(x["slower_gt_1_5"] for x in rows),
    )
    drops = [geo(rows[:i] + rows[i + 1 :]) for i in range(len(rows))] if len(rows) > 1 else []
    result.update(
        geomean=geo(rows),
        omit_min=min(drops, default="NA"),
        omit_max=max(drops, default="NA"),
        wall_geomean=geo(rows, "wall_ns"),
        cpu_geomean=geo(rows, "cpu_us"),
    )
    for clock in CLOCKS:
        v = [r["delta_" + clock] for r in rows]
        result["delta_sum_" + clock] = sum(v) if v else "NA"
        result["delta_mean_" + clock] = sum(v) / len(v) if v else "NA"
    v = [r["delta_native_ns"] for r in rows]
    result.update(
        delta_median_native_ns=median(v) if v else "NA",
        delta_min_native_ns=min(v, default="NA"),
        delta_max_native_ns=max(v, default="NA"),
    )
    return result


def combined(matches):
    assert len(matches) == 3 and {r["case"] for r in matches} == set(CONTROLS)
    first = matches[0]
    # Keep only session-level identity and order. Case fields, ratios,
    # positions and prefixes vary across the three calls.
    row = {
        key: first[key]
        for key in (
            "block",
            "baseline_first",
            *(
                f"{side}_{field}"
                for side, field in product(
                    ("baseline", "candidate"),
                    ("slot", "arm_position", "block_slot", "prior_session"),
                )
            ),
        )
    }
    assert all(all(match[key] == value for key, value in row.items()) for match in matches)
    row["calls"] = len(matches)
    for k in (
        "slower",
        "faster_gt_1_5",
        "slower_gt_1_5",
        *(p + c for p, c in product(("baseline_", "candidate_", "delta_"), CLOCKS)),
    ):
        row[k] = sum(r[k] for r in matches)
    return row


def sensitivity(rows):
    """Descriptive order bounds with predecessor carried across API and block boundaries."""
    assert len(rows) == 6

    def mismatch(keys):
        counts = [
            Counter(tuple(r[side + k] for k in keys) for r in rows)
            for side in ("baseline_", "candidate_")
        ]
        return 6 - sum((counts[0] & counts[1]).values())

    missing = {k: mismatch((k,)) for k in ("arm_position", "block_slot", "prior_session")}
    assert missing["arm_position"] == 0
    missing["separable"] = missing["block_slot"] + missing["prior_session"]
    missing["joint"] = mismatch(("block_slot", "prior_session"))
    v = geo(rows)
    for name, n in missing.items():
        record = dict(
            factor=name,
            unmatched=n,
            geomean=v,
            parity_cap=max(v, 1 / v) ** (6 / n) if n else "NA",
        )
        for cap in (1.05, 1.10, 1.25, 1.50):
            f = cap ** (n / 6)
            record[f"low_{cap:.2f}"] = v / f
            record[f"high_{cap:.2f}"] = v * f
        yield record


def strata(rows):
    for label, condition in (
        ("no_target", lambda h: h == "-"),
        ("any_target", lambda h: h != "-"),
        ("before_P", lambda h: "P" not in h),
        ("after_P", lambda h: "P" in h),
        ("before_C", lambda h: "C" not in h),
        ("after_C", lambda h: "C" in h),
        ("before_G", lambda h: "G" not in h),
        ("after_G", lambda h: "G" in h),
        ("only_P", lambda h: h == "P"),
        ("only_CG", lambda h: set(h) == set("CG")),
        ("all_three", lambda h: set(h) == set("CPG")),
    ):
        yield label, [r for r in rows if condition(r["targets"])]


def history_means(rows):
    return {
        "mean_" + side + "_" + k: sum(r[side + "_" + k] for r in rows) / len(rows)
        if rows
        else "NA"
        for k in (*CLOCKS, "prior_native_ns")
        for side in ("baseline", "candidate")
    }


def interaction(rows):
    """History strata are different blocks, so compare descriptive cell means only."""
    cuts = {
        "any_target": lambda r: r["targets"] != "-",
        "P": lambda r: "P" in r["prefix"],
        "C": lambda r: "C" in r["prefix"],
        "G": lambda r: "G" in r["prefix"],
    }
    for name, assigned in cuts.items():
        for order, group in [
            ("all", rows),
            ("baseline_first", [r for r in rows if r["baseline_first"]]),
            ("candidate_first", [r for r in rows if not r["baseline_first"]]),
        ]:
            before = [r for r in group if not assigned(r)]
            after = [r for r in group if assigned(r)]
            ok = bool(before and after)
            interaction = geo(before) / geo(after) if ok else "NA"
            diff = (
                (
                    sum(r["delta_native_ns"] for r in after) / len(after)
                    - sum(r["delta_native_ns"] for r in before) / len(before)
                )
                if ok
                else "NA"
            )
            yield dict(
                exposure=name,
                arm_order=order,
                n_before=len(before),
                n_after=len(after),
                baseline_over_candidate_before=geo(before),
                baseline_over_candidate_after=geo(after),
                relative_penalty=interaction,
                delta_change_ns=diff,
            )


def paired_pass(cold, repeat):
    paired = list(zip(cold, repeat, strict=True))
    assert len(paired) == 6 and all(
        a["block"] == b["block"]
        and a["baseline_slot"] == b["baseline_slot"]
        and a["candidate_slot"] == b["candidate_slot"]
        for a, b in paired
    )
    return dict(
        n=len(paired),
        cold=geo(cold),
        repeat=geo(repeat),
        cold_loss_repeat_win=sum(
            a["delta_native_ns"] > 0 > b["delta_native_ns"] for a, b in paired
        ),
        cold_win_repeat_loss=sum(
            a["delta_native_ns"] < 0 < b["delta_native_ns"] for a, b in paired
        ),
        lose_both=sum(a["delta_native_ns"] > 0 and b["delta_native_ns"] > 0 for a, b in paired),
        win_both=sum(a["delta_native_ns"] < 0 and b["delta_native_ns"] < 0 for a, b in paired),
        any_tie=sum(a["delta_native_ns"] == 0 or b["delta_native_ns"] == 0 for a, b in paired),
        cold_over_repeat=geo(cold) / geo(repeat),
        cold_disadvantage_larger=sum(
            a["baseline_native_ns"] * b["candidate_native_ns"]
            < b["baseline_native_ns"] * a["candidate_native_ns"]
            for a, b in paired
        ),
    )


def check_switch(observations, switches):
    """Rebuild each pass ratio directly from unpaired observation clocks."""
    assert len(switches) == len(MODES) * len(PAIRS) * (len(CONTROLS) + 1)
    for row in switches:
        scope = row["scope"]
        cases = CONTROLS if scope == "controls" else (scope,)

        def total(arm, cache, block):
            return sum(
                observations[row["mode"], cache, block, case, row[arm]]["native_ns"]
                for case in cases
            )

        def slowdown(cache, block):
            return Fraction(total("candidate", cache, block), total("baseline", cache, block))

        assert row["cold_disadvantage_larger"] == sum(
            slowdown("cold", b) > slowdown("repeat", b) for b in range(6)
        ), row


def reconcile(data, summary, matches):
    """Compare every published short-control contrast, aggregate and positive delta."""
    public = {
        (r["mode"], r["pass"], r["baseline"], r["candidate"], r["scope"]): r
        for r in data["tables/contrasts.tsv"]
        if r["scope"] in (*CONTROLS, "controls")
    }
    assert len(public) == len(summary) == 192
    for row in summary:
        r = public[row["mode"], row["cache"], row["baseline"], row["candidate"], row["scope"]]
        assert row["calls"] == int(r["assigned"]) == int(r["paired"])
        assert row["n"] == 6 and row["earlier_n"] == row["later_n"] == 3
        for k in ("wins", "ties", "losses", "faster_gt_1_5", "slower_gt_1_5"):
            assert row[k] == int(r[k]), k
        for k in ("geomean", "omit_min", "omit_max", "baseline_first", "candidate_first"):
            assert f"{row[k]:.6f}" == r[k], (k, row[k], r[k])
    keys = ("mode", "baseline", "candidate", "case", "block")
    original = {
        (r["pass"], *(r[k] for k in keys)): (
            int(r["baseline_ns"]),
            int(r["candidate_ns"]),
            int(r["delta_ns"]),
            int(r["slower_gt_1_5"]),
        )
        for r in data["tables/regressions.tsv"]
        if r["case"] in CONTROLS
    }
    observed = {
        (r["cache"], *(str(r[k]) for k in keys)): (
            r["baseline_native_ns"],
            r["candidate_native_ns"],
            r["delta_native_ns"],
            r["slower_gt_1_5"],
        )
        for r in matches
        if r["slower"]
    }
    assert observed == original and len(matches) == 864


def retrospective_budget(data):
    """A workload sizing proxy only. No actual crossover clocks exist."""
    t = data["timing.json.gz"]
    for m, a in product(MODES, ("unset", "power", "all")):
        sessions = [s for s in t["sessions"] if (s["mode"], s["arm"]) == (m, a)]
        calls = [q for q in t["calls"] if (q["mode"], q["arm"]) == (m, a)]
        assert len(sessions) == 6 and len(calls) == 72
        starts = 2 * sum(s["startup_ns"] for s in sessions)
        overhead = 2 * (
            sum(s["outer_ns"] - s["startup_ns"] for s in sessions)
            - sum(q["wall_ns"] for q in calls)
        )
        primers = sum(
            q["wall_ns"] for q in calls if q["case"] in (P, R) and q["cache"] == "cold"
        )
        probes = 2 * sum(q["wall_ns"] for q in calls if q["case"] in (X, B))
        yield dict(
            mode=m,
            arm=a,
            sessions=12,
            planned_calls=60,
            old_startup_twice_ns=starts,
            old_other_twice_ns=overhead,
            primer_wall_ns=primers,
            probe_wall_twice_ns=probes,
            proxy_total_ns=starts + overhead + primers + probes,
        )


def run(out, source=SOURCE):
    data = packet(source)
    check_packet(data)
    obs = controls(data)
    tables = {
        name: []
        for name in (
            "observations",
            "pairs",
            "summary",
            "history",
            "interaction",
            "order",
            "switch",
            "decomposition",
            "paths10",
        )
    }
    tables["observations"] = list(obs.values())
    full = {}
    for mode, (base, trial) in product(MODES, PAIRS):
        states = {}
        for cache in PASSES:
            key = dict(mode=mode, cache=cache, baseline=base, candidate=trial)
            by_case = {
                q: [match(obs, mode, cache, b, q, base, trial) for b in range(6)]
                for q in CONTROLS
            }
            for rows in by_case.values():
                tables["pairs"].extend(rows)
            by_case["controls"] = [
                combined([by_case[q][b] for q in CONTROLS]) for b in range(6)
            ]
            for scope, rows in by_case.items():
                desc = dict(key, scope=scope)
                states[cache, scope] = rows
                result = summarize(rows)
                full[mode, cache, scope, base, trial] = result
                tables["summary"].append(dict(desc, **result))
                if scope != "controls" and cache == "cold":
                    for group, part in strata(rows):
                        tables["history"].append(
                            dict(desc, history=group, **summarize(part), **history_means(part))
                        )
                    for item in interaction(rows):
                        tables["interaction"].append(dict(desc, **item))
                if (base, trial) in PRIMARY or (base, trial) == ("unset", "power"):
                    for bound in sensitivity(rows):
                        tables["order"].append(dict(desc, **bound))
        for q in (*CONTROLS, "controls"):
            tables["switch"].append(
                dict(
                    mode=mode,
                    scope=q,
                    baseline=base,
                    candidate=trial,
                    **paired_pass(states["cold", q], states["repeat", q]),
                )
            )
    for m, k, q in product(MODES, PASSES, (*CONTROLS, "controls")):
        ma, mu, ua = (full[m, k, q, *pair] for pair in PRIMARY)
        row = dict(mode=m, cache=k, scope=q, blocks=6)
        for label, d in (("main_all", ma), ("main_unset", mu), ("unset_all", ua)):
            for stat in (
                "geomean",
                "losses",
                "slower_gt_1_5",
                "delta_mean_native_ns",
                "wall_geomean",
                "cpu_geomean",
            ):
                row[label + "_" + stat] = d[stat]
        for metric in ("geomean", "wall_geomean", "cpu_geomean"):
            assert abs(ma[metric] - mu[metric] * ua[metric]) < 1e-12
        for clock in CLOCKS:
            field = "delta_sum_" + clock
            assert ma[field] == mu[field] + ua[field]
        tables["decomposition"].append(row)
    for m, b in product(MODES, range(6)):
        arms = sorted(
            (
                v
                for v in obs.values()
                if (v["mode"], v["block"], v["cache"], v["case"]) == (m, b, "cold", X)
            ),
            key=lambda v: v["slot"],
        )
        x = arms[0]
        assert len(arms) == 6 and all(r["prefix"] == x["prefix"] for r in arms)
        assert ("P" in x["prefix"]) == (x["ordinal"] >= 4) and (x["targets"] == "-") == (
            x["ordinal"] <= 2
        )
        row = dict(
            mode=m,
            block=b,
            ordinal=x["ordinal"],
            order=x["order"],
            prefix=x["prefix"],
            targets=x["targets"],
            arm_order=",".join(v["arm"] for v in arms),
        )
        for arm in ("main", "unset", "all", "power", "chain", "group"):
            a, t = [obs[m, cache, b, X, arm] for cache in PASSES]
            for label, v in (
                ("cold_ns", a["native_ns"]),
                ("repeat_ns", t["native_ns"]),
                ("prior_native_ns", a["prior_native_ns"]),
                ("prior_peak_bytes", a["prior_peak_bytes"]),
            ):
                row[arm + "_" + label] = v
        tables["paths10"].append(row)
    check_switch(obs, tables["switch"])
    reconcile(data, tables["summary"], tables["pairs"])
    tables["budget_proxy"] = list(retrospective_budget(data))
    out.mkdir(mode=0o700)
    for name, rows in tables.items():
        save(out / (name + ".tsv"), rows)
    print(
        "Checked 72 diagnostic and 864 timing calls, 432 control observations, 864 reused contrasts,"
    )
    print(
        "192 published summaries and all control regressions, preserving session and query order."
    )


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit("analyse.py NEW_OUTPUT [MERGED_PACKET]")
    run(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) == 3 else SOURCE)
