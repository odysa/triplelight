"""Paired timings and resource accounting. Keep failures separate from answer distributions."""

from collections import Counter
from decimal import Decimal, localcontext
from math import prod

from checks import APIS, ARMS, ENABLED, PROBES, CASES, PASSES, HDT, TYPED, need, verify

CLOCKS = ("native_ns", "wall_ns")
FIELDS = (
    "ready_ns",
    "peak_rss_kib",
    "cgroup_peak_bytes",
    "resident_pages",
    "user_us",
    "system_us",
    "minor_faults",
    "major_faults",
    "inblock",
    "oublock",
)


def pct(values):
    xs = sorted(values)
    n = len(xs)
    need(n > 0, "empty distribution")
    return dict(
        n=n,
        minimum=xs[0],
        maximum=xs[-1],
        total=sum(xs),
        **{"p" + str(p): xs[(p * n + 99) // 100 - 1] for p in (50, 95, 99)},
    )


def distribution(values):
    need(
        len(values) == 8 and all(type(v) is int and v > 0 for v in values),
        "incomplete timing cell",
    )
    return dict(
        **pct(values),
        serial_qps=round(len(values) * 1e9 / sum(values), 9),
        blocks=values,
    )


def ratio(values, reference, before=None):
    need(
        len(values) == len(reference) == 8 and min(values + reference) > 0,
        "unpaired timing",
    )
    with localcontext() as ctx:
        ctx.prec = 48
        base = prod(reference)
        treatment = prod(values)

        def gm(a, b, n):
            return float(round((Decimal(a) / b) ** (Decimal(1) / n), 9))

        order = {}
        if before is not None:
            need(len(before) == 8 and sum(before) == 4, "relative order imbalance")
            for name, flag in (("earlier", True), ("later", False)):
                ix = [i for i in range(8) if before[i] == flag]
                order[name] = gm(
                    prod(values[i] for i in ix), prod(reference[i] for i in ix), len(ix)
                )
        mirror = [
            gm(
                treatment // prod(values[i : i + 2]),
                base // prod(reference[i : i + 2]),
                6,
            )
            for i in range(0, 8, 2)
        ]
        paired = gm(treatment, base, 8)
        leave = [gm(treatment // values[i], base // reference[i], 7) for i in range(8)]
    pairs = list(zip(values, reference, strict=True))
    ratios = [round(x / y, 9) for x, y in pairs]
    return dict(
        geometric_ratio=paired,
        sum_ratio=round(sum(values) / sum(reference), 9),
        faster=sum(x < y for x, y in pairs),
        ties=sum(x == y for x, y in pairs),
        slower=sum(x > y for x, y in pairs),
        slower_blocks=[i for i, (x, y) in enumerate(pairs, 1) if x > y],
        worst_block=ratios.index(max(ratios)) + 1,
        worst_ratio=max(ratios),
        omit_min=min(leave),
        omit_max=max(leave),
        block_ratios=ratios,
        omit_each=leave,
        omit_mirrors=mirror,
        **order,
    )


def timing(timed, high):
    cells, pairs, failures = [], [], []
    for api in APIS:
        for sample in PASSES:
            eligible = {}
            for arm in ARMS:
                group = [
                    c
                    for c in timed
                    if c["api"] == api and c["sample"] == sample and c["arm"] == arm
                ]
                need(
                    [r["block"] for r in group] == list(range(1, 9)),
                    "missing timed block",
                )
                statuses = Counter(row["status"] for row in group)
                ok = statuses["match"] == 8
                verified = (api, arm) in high
                cell = dict(
                    api=api,
                    sample=sample,
                    arm=arm,
                    outcomes=dict(statuses),
                    assigned=len(group),
                    correct=statuses["match"],
                    verified_high=verified,
                    ratio_eligible=ok and verified,
                )
                if ok:
                    for clock in CLOCKS:
                        cell[clock] = distribution([c[clock] for c in group])
                    if verified:
                        eligible[arm] = cell
                else:
                    failed = [c for c in group if c["status"] == "memory_limit"]
                    if failed:
                        failures.append(
                            dict(
                                api=api,
                                sample=sample,
                                arm=arm,
                                **{
                                    clock: pct([c[clock] for c in failed])
                                    for clock in CLOCKS
                                },
                            )
                        )
                cells.append(cell)
            base, arm = ENABLED
            if base in eligible and arm in eligible:
                before = [
                    r["arm"] == arm
                    for r in timed
                    if r["api"] == api and r["sample"] == sample and r["arm"] in ENABLED
                ][::2]
                for field in CLOCKS:
                    pairs.append(
                        dict(
                            api=api,
                            sample=sample,
                            arm=arm,
                            denominator=base,
                            field=field,
                            **ratio(
                                eligible[arm][field]["blocks"],
                                eligible[base][field]["blocks"],
                                before,
                            ),
                        )
                    )
    return cells, pairs, failures


def assigned(calls, probes):
    controls, targets = [], []
    markers = {(p["phase"], p["unit"]): p for p in probes}
    for row in calls:
        if row["phase"] == "timed":
            continue
        point = {
            k: row[k]
            for k in (
                "phase",
                "unit",
                "case",
                "api",
                "arm",
                "budget_mib",
                "status",
                "rows",
            )
        }
        if row["case"] != "target":
            controls.append(point)
            continue
        trace = markers.get((row["phase"], row["unit"]))
        point["route"] = trace["decision"] if trace else "outside"
        point["direct"] = point["route"] == "accepted" and row["status"] == "match"
        point["fallback"] = point["route"] == "declined" and row["status"] == "match"
        targets.append(point)
    return controls, targets


def diagnosis(controls, targets, budget):
    """Cell-level gates on verified diagnosis only. Accepted-counter conflicts are checked upstream."""
    need(budget in (1, 1024), "diagnostic gate budget")
    gate = {}
    for api in APIS:
        for arm in ENABLED if budget == 1 else ARMS:

            def cell(row):
                return row["phase"] == "diagnostic" and (row["api"], row["arm"]) == (
                    api,
                    arm,
                )

            group = [r for r in controls if cell(r)]
            need(
                Counter(c["case"] for c in group) == Counter(list(CASES)[1:]),
                "control coverage",
            )
            (row,) = [r for r in targets if cell(r) and r["budget_mib"] == budget]
            ok = (
                all(c["status"] == "match" for c in group)
                and row["status"] == "match"
                and (arm not in ENABLED or row["direct"])
            )
            gate[api + "_" + arm] = dict(eligible=ok, diagnostic_unit=row["unit"])
    return gate


def confirmation(low, targets):
    result = {}
    for api in APIS:
        for arm in ENABLED:
            key = api + "_" + arm
            need(
                low[key]["eligible"], "observed confirmations require direct diagnosis"
            )
            direct = [
                r["unit"]
                for r in targets
                if r["phase"] == "confirm"
                and r["api"] == api
                and r["arm"] == arm
                and r["direct"]
            ]
            need(len(direct) == 12, "incomplete confirmation")
            result[key] = dict(
                **low[key], assigned=12, direct=direct, verified_all=True
            )
    return result


def service_pairs(workers, probes):
    """One process peak per service. The two passes cannot be counted as two peaks."""
    grouped = {}
    for w in workers:
        if w["case"] == "target" and w["arm"] in ENABLED:
            key = (w["phase"], w["api"], w["block"], w["budget_mib"])
            pair = grouped.setdefault(key, {})
            need(w["arm"] not in pair, "duplicate service")
            pair[w["arm"]] = w
    traces = {(p["phase"], p["unit"]): p for p in probes}
    results = []
    for (phase, api, block, budget), pair in grouped.items():
        incumbent, candidate = (pair[arm] for arm in ENABLED)
        row = dict(
            phase=phase,
            api=api,
            block=block,
            budget_mib=budget,
            paged_unit=incumbent["unit"],
            age_minima_unit=candidate["unit"],
            age_minima_order="earlier"
            if candidate["unit"] < incumbent["unit"]
            else "later",
            rss_delta_kib=candidate["peak_rss_kib"] - incumbent["peak_rss_kib"],
            cgroup_delta_bytes=candidate["cgroup_peak_bytes"]
            - incumbent["cgroup_peak_bytes"],
        )
        for name in FIELDS:
            if name not in ("peak_rss_kib", "cgroup_peak_bytes"):
                row["delta_" + name] = candidate[name] - incumbent[name]
        if phase != "timed":

            def counters(w):
                p = traces[phase, w["unit"]]
                return (
                    {k: p[k] for k in (*PROBES, "stack_bytes", "scc_bytes")}
                    | {
                        k: p["sparse"][k]
                        for k in ("active_peak", "depth_peak", "bucket_peak")
                    }
                    | dict(
                        physical_total=p["total_seeks"],
                        component_peak_bytes=p["component_peak"],
                    )
                )

            old, new = counters(incumbent), counters(candidate)
            row["changes"] = {k: new[k] - v for k, v in old.items()}
        results.append(row)
    need(
        len(results) == 50 and sum("changes" in r for r in results) == 34,
        "service pairing",
    )
    return results


def summary(table):
    workers, probes = verify(table)
    calls = table["calls"]
    phases = {}
    memory = []
    for info in table["phases"]:
        phase = info["phase"]
        observed = [w for w in workers if w["phase"] == phase]
        phases[phase] = dict(
            info,
            worker_exit_counts=dict(Counter(str(w["exit_code"]) for w in observed)),
        )
        groups = {}
        for row in observed:
            groups.setdefault(
                (row["api"], row["arm"], row["case"], row["budget_mib"]), []
            ).append(row)
        for (api, arm, case, budget), group in groups.items():
            memory.append(
                dict(
                    phase=phase,
                    api=api,
                    arm=arm,
                    case=case,
                    budget_mib=budget,
                    services=len(group),
                    **{k: pct([w[k] for w in group]) for k in FIELDS},
                )
            )
    controls, targets = assigned(calls, probes)
    attribution = diagnosis(controls, targets, 1024)
    high = {
        (api, arm)
        for api in APIS
        for arm in ARMS
        if attribution[api + "_" + arm]["eligible"]
    }
    cells, pairs, failures = timing([r for r in calls if r["phase"] == "timed"], high)
    need(
        len(cells) == 16
        and len(pairs) == 8
        and sum(x["ratio_eligible"] for x in cells) == 8,
        "paired denominators",
    )
    success = sum(c["status"] == "match" for c in calls)
    need(
        success == 156 and len(calls) - success == 80 and len(controls) == 24,
        "combined verdicts",
    )
    service = service_pairs(workers, probes)
    return dict(
        hdt_receipt=HDT,
        answer_commitment=TYPED,
        reference_rows=CASES,
        phases=phases,
        assignments=len(calls),
        matches=success,
        services=len(workers),
        cells=cells,
        pairs=pairs,
        memory=memory,
        physical=probes,
        controls=controls,
        target=targets,
        confirmation=confirmation(diagnosis(controls, targets, 1), targets),
        timed_attribution=attribution,
        limits=failures,
        service_pairs=service,
    )


def tsv(header, rows):
    out = [header.replace(" ", "\t")]
    for row in rows:
        need(len(row) == len(header.split()), "derived table width")
        out.append("\t".join("-" if x is None else str(x) for x in row))
    return ("\n".join(out) + "\n").encode("ascii")


def tables(data):
    cells = {(x["api"], x["sample"], x["arm"]): x for x in data["cells"]}
    latency = []
    for c in cells.values():
        for clock in CLOCKS:
            dist = c.get(clock, {})
            latency.append(
                [
                    c["api"],
                    c["sample"],
                    c["arm"],
                    clock,
                    c["assigned"],
                    c["correct"],
                    c["outcomes"].get("memory_limit", 0),
                    *[
                        dist.get(k)
                        for k in ("p50", "p95", "p99", "total", "serial_qps")
                    ],
                ]
            )
    pairs, losses = [], []
    pair_fields = "api sample field arm denominator geometric_ratio sum_ratio faster ties slower worst_block worst_ratio omit_min omit_max earlier later".split()
    for row in data["pairs"]:
        pairs.append(
            [row[k] for k in pair_fields] + row["block_ratios"] + row["omit_mirrors"]
        )
        api, part, clock, arm, ref = (row[k] for k in pair_fields[:5])
        for i in row["slower_blocks"]:
            candidate = cells[api, part, arm][clock]["blocks"][i - 1]
            base = cells[api, part, ref][clock]["blocks"][i - 1]
            losses.append(
                [
                    api,
                    part,
                    clock,
                    arm,
                    ref,
                    i,
                    candidate,
                    base,
                    candidate - base,
                    row["block_ratios"][i - 1],
                ]
            )
    physical = []
    sparse = []
    details = sorted({k for p in data["physical"] for k in p["sparse"]})
    for item in data["physical"]:
        common = {key: value for key, value in item.items() if key != "sparse"}
        physical.append(list(common.values()))
        sparse.append(
            [item[k] for k in ("phase", "unit", "api", "arm", "budget_mib")]
            + [item["sparse"].get(k) for k in details]
        )
    service = data["service_pairs"]
    fields = [k for k in service[0] if k != "changes"]
    changes = sorted(service[0]["changes"])
    rows = [
        [p[k] for k in fields] + [p.get("changes", {}).get(k) for k in changes]
        for p in service
    ]
    memory = []
    for x in data["memory"]:
        for k in FIELDS:
            memory.append(
                [
                    x[name]
                    for name in (
                        "phase",
                        "api",
                        "arm",
                        "case",
                        "budget_mib",
                        "services",
                    )
                ]
                + [k]
                + [x[k][f] for f in ("minimum", "p50", "maximum")]
            )
    limits = [
        [
            c["api"],
            c["sample"],
            c["arm"],
            clock,
            *[c[clock][k] for k in ("n", "minimum", "p50", "maximum")],
        ]
        for c in data["limits"]
        for clock in CLOCKS
    ]
    return {
        "latency.tsv": tsv(
            "api sample arm clock assigned correct memory_limit p50_ns p95_ns p99_ns total_ns serial_qps",
            latency,
        ),
        "pairs.tsv": tsv(
            " ".join(pair_fields)
            + " "
            + " ".join("b" + str(i) for i in range(1, 9))
            + " omit_1_2 omit_3_4 omit_5_6 omit_7_8",
            pairs,
        ),
        "losses.tsv": tsv(
            "api sample clock arm denominator block arm_ns denominator_ns excess_ns ratio",
            losses,
        ),
        "accounting.tsv": tsv(" ".join(common), physical),
        "capacity.tsv": tsv(
            "phase unit api arm budget_mib " + " ".join(details), sparse
        ),
        "service-pairs.tsv": tsv(
            " ".join(fields + ["delta_" + k for k in changes]), rows
        ),
        "resources.tsv": tsv(
            "phase api arm case budget_mib services quantity minimum p50 maximum",
            memory,
        ),
        "time-to-limit.tsv": tsv(
            "api sample arm clock refusals minimum_ns p50_ns maximum_ns", limits
        ),
    }
