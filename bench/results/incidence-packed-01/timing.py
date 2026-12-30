"""Paired first and repeat passes. The four positions share a machine and data."""

from collections import Counter

from evidence import CLOCKS, DATA, Stage, csv_bytes, population, require


def strata(selected):
    subsets = {k: [] for k in ("all", "few_labels", "mixed", "many_labels", "large", "smaller")}
    for i, (_, n, g, _, _) in enumerate(selected):
        labels = "few_labels" if 4 * g <= n else "many_labels" if 10 * g >= 9 * n else "mixed"
        for key in ("all", labels, "large" if n >= 1_000_000 else "smaller"):
            subsets[key].append(i)
    return {k: v for k, v in subsets.items() if v}


def compare(rows, before, after, indices, full):
    a = sorted(before[i] for i in indices)
    b = sorted(after[i] for i in indices)
    differences = [after[i] - before[i] for i in indices]
    n = sum(rows[i][1] for i in indices)
    summary = dict(
        predicates=len(a),
        n=n,
        guard_ns=sum(a),
        joint_ns=sum(b),
        delta_ns=sum(differences),
        wins=sum(x < 0 for x in differences),
        losses=sum(x > 0 for x in differences),
        ties=differences.count(0),
    )
    for arm, values in (("guard", a), ("joint", b)):
        for q in (50, 95, 99):
            summary[f"{arm}_p{q}_ns"] = values[(q * len(a) - 1) // 100]
    if full:
        p, q = full
        summary.update(
            guard_pass_ns=p,
            joint_pass_ns=q,
            delta_pass_ns=q - p,
            guard_rows_per_s=(10**9 * n) // p,
            joint_rows_per_s=(10**9 * n) // q,
        )
    added = sum(x for x in differences if x > 0)
    saved = -sum(x for x in differences if x < 0)
    require(added - saved == summary["delta_ns"] == sum(b) - sum(a), "loss reconstruction")
    return summary, added, saved


def reports():
    stage = Stage("time")
    require(tuple(job[0] for job in stage.reg["jobs"]) == CLOCKS, "ABBA assignment")
    selected = population(stage)
    process, totals, slower = [], [], []
    frames = {}
    for name in CLOCKS:
        arm = name.split("-")[1]
        a, b = stage.records(name, selected, arm, 2)
        first, repeat = a[0][7], b[0][7]
        before = [r[6] for r in a]
        after = [r[6] for r in b]
        frames[name] = [(first, before), (repeat, after)]
        meta = stage.report["resources"][name]
        ns = meta["elapsed_ns"]
        process.append(
            (
                name,
                sum(before),
                first - sum(before),
                first,
                sum(after),
                repeat - sum(after),
                repeat,
                ns - first - repeat,
                ns,
                meta["user_s"],
                meta["system_s"],
                meta["rss_bytes"],
                meta["minor_faults"],
                meta["major_faults"],
            )
        )
    cohorts = strata(selected)
    declared = stage.report["results"]
    passes = 0
    for leg in (0, 1):
        for pos, phase in enumerate(("first", "repeat")):
            tag = f"leg{leg}/{phase}"
            g, before = frames[f"leg{leg}-guard"][pos]
            j, after = frames[f"leg{leg}-joint"][pos]
            for i in range(len(selected)):
                if before[i] < after[i]:
                    slower.append(
                        (leg, pos, selected[i][0], before[i], after[i], after[i] - before[i])
                    )
            for key, indices in cohorts.items():
                clocks = (g, j) if key == "all" else None
                result, added, saved = compare(selected, before, after, indices, clocks)
                require(result == declared[tag][key], tag + " " + key + " counters")
                totals.append(
                    (
                        leg,
                        phase,
                        key,
                        result["predicates"],
                        result["n"],
                        result["guard_ns"],
                        result["joint_ns"],
                        result["delta_ns"],
                        result["wins"],
                        result["ties"],
                        result["losses"],
                        saved,
                        added,
                        result["guard_p50_ns"],
                        result["joint_p50_ns"],
                        result["guard_p95_ns"],
                        result["joint_p95_ns"],
                        result["guard_p99_ns"],
                        result["joint_p99_ns"],
                    )
                )
                if clocks and j < g and result["delta_ns"] < 0:
                    passes += 1
    require(passes == declared["pass_and_kernel_wins_of_four"], "pass decision")
    losses = csv_bytes("leg pass predicate guard_ns joint_ns added_ns", slower)
    stage.table("losses", losses)
    require(losses == (DATA / "losses.csv").read_bytes(), "loss table")
    distribution = {k: Counter() for k in range(5)}
    costs = []
    for i, (p, n, g, _, _) in enumerate(selected):
        before = [frames[f"leg{a}-guard"][b][1][i] for a in (0, 1) for b in (0, 1)]
        after = [frames[f"leg{a}-joint"][b][1][i] for a in (0, 1) for b in (0, 1)]
        delta = [y - x for x, y in zip(before, after, strict=True)]
        k = sum(v > 0 for v in delta)
        distribution[k].update(
            predicates=1,
            n=n,
            guard_ns=sum(before),
            joint_ns=sum(after),
            delta_ns=sum(delta),
            added_ns=sum(max(0, x) for x in delta),
            saved_ns=sum(max(0, -x) for x in delta),
        )
        costs.append((sum(delta), p, n, g, k, sum(before), sum(after), *delta))
    columns = "predicates n guard_ns joint_ns delta_ns saved_ns added_ns"
    require(sum(k * v["predicates"] for k, v in distribution.items()) == len(slower), "incidences")
    require(
        sum(v["added_ns"] for v in distribution.values()) == sum(x[-1] for x in slower), "loss sum"
    )
    return {
        "clocks": csv_bytes(
            "job first_kernels_ns first_other_ns first_pass_ns repeat_kernels_ns "
            "repeat_other_ns repeat_pass_ns outside_passes_ns worker_ns user_s "
            "system_s rss_bytes minor_faults major_faults",
            process,
        ),
        "timing": csv_bytes(
            "leg phase cohort predicates n guard_ns joint_ns delta_ns wins ties "
            "losses saved_ns added_ns guard_p50_ns joint_p50_ns guard_p95_ns "
            "joint_p95_ns guard_p99_ns joint_p99_ns",
            totals,
        ),
        "recurrence": csv_bytes(
            "slower_positions " + columns,
            [(k, *(v[c] for c in columns.split())) for k, v in distribution.items()],
        ),
        "largest": csv_bytes(
            "delta_ns predicate n g slower_positions guard_ns joint_ns "
            "leg0_first_delta_ns leg0_repeat_delta_ns leg1_first_delta_ns "
            "leg1_repeat_delta_ns",
            sorted(costs, reverse=True)[:10],
        ),
    }
