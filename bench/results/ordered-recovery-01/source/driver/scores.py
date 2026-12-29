"""Locked paired contrasts. Use exact positive ratios until reporting."""

import itertools
import math
from fractions import Fraction

from panel import APIS, ARMS, BASES, BLOCKS, PAIRS, SECTIONS


def gm(values):
    """Round a geometric mean of exact positive ratios to 6 places, ties to even."""
    ratios = list(values)
    assert ratios and min(ratios) > 0
    n, scale = len(ratios), 10**6
    if n == 1:
        return float(round(ratios[0], 6))
    product = math.prod(ratios)
    target = product.numerator * scale**n
    denom = product.denominator
    lo, hi = 0, int(max(ratios) * scale) + 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if mid**n * denom <= target:
            lo = mid
        else:
            hi = mid
    delta = (target << n) - (2 * lo + 1) ** n * denom
    return (lo + int(delta > 0 or (delta == 0 and lo % 2))) / scale


def distribution(values):
    ordered = sorted(values)
    n = len(ordered)
    return {
        "n": n,
        "total_ns": sum(ordered),
        **{f"p{q}_ns": ordered[(q * n - 1) // 100] for q in (50, 95, 99)},
        "max_ns": ordered[-1],
        "serial_qps": round(n * 1e9 / sum(ordered), 3),
    }


PERCENTILES = ("p50_ns", "p95_ns", "p99_ns")


def loss(xs):
    """Loss of a geometric mean before rounding."""
    return math.prod(xs) > 1


def summarize(blocks, levels):
    """Give equal mass to each key within block and each block within a cell."""
    all_ratios = list(itertools.chain.from_iterable(blocks))
    assert len(levels) == len(blocks) == 12
    assert len({len(row) for row in blocks}) == 1

    def select(pred):
        chosen = [b for b, spec in zip(blocks, levels, strict=True) if pred(spec)]
        assert len(chosen) == 6
        return gm(itertools.chain.from_iterable(chosen))

    mirrors = [blocks[i] + blocks[i + 1] for i in range(0, 12, 2)]
    omitted = [gm(itertools.chain.from_iterable(mirrors[:i] + mirrors[i + 1 :])) for i in range(6)]
    return dict(
        n=len(all_ratios),
        gm=gm(all_ratios),
        call_losses=sum(x > 1 for x in all_ratios),
        ties=sum(x == 1 for x in all_ratios),
        block_losses=sum(map(loss, blocks)),
        mirror_losses=sum(map(loss, mirrors)),
        earlier=select(lambda spec: spec["earlier"]),
        later=select(lambda spec: not spec["earlier"]),
        ids_first=select(lambda spec: spec["lead"] == "ids"),
        http_first=select(lambda spec: spec["lead"] == "http"),
        forward=select(lambda spec: spec["block"] % 2 == 0),
        reverse=select(lambda spec: spec["block"] % 2 == 1),
        omit_mirror_min=min(omitted),
        omit_mirror_max=max(omitted),
        **{f"mirror_{i}": gm(row) for i, row in enumerate(mirrors)},
    )


def contrast(tables, cell, keys, population, group, pair):
    a, b = pair
    schema = dict(**group, pair=pair)
    blocks, levels, metrics = [], [], []
    for block in BLOCKS:
        left = [cell[block, k, a] for k in keys]
        right = [cell[block, k, b] for k in keys]
        positions = left[0]["position"], right[0]["position"]
        level = dict(**schema, block=block, lead=left[0]["lead"], earlier=positions[0] < positions[1])
        levels.append(level)
        ratios = []
        for u, v in zip(left, right, strict=True):
            assert all(u[k] == v[k] for k in ("lead", "ordinal", "case_position", "key", "route"))
            assert positions == (u["position"], v["position"])
            x, y = u["ns"], v["ns"]
            ratios.append(Fraction(x, y))
            tables["actions"].append(
                dict(
                    **level,
                    key=u["key"],
                    position=u["case_position"],
                    start=u["start"],
                    candidate_route=u["predicted_action"],
                    control_route=v["predicted_action"],
                    hidden_sensitive=u["hidden_sensitive"],
                    candidate_ns=x,
                    control_ns=y,
                    ratio=gm(ratios[-1:]),
                    loss=x > y,
                )
            )
        blocks.append(ratios)
        x = distribution(r["ns"] for r in left)
        y = distribution(r["ns"] for r in right)
        raw = {k: Fraction(x[k], y[k]) for k in ("total_ns", *PERCENTILES)}
        metrics.append(raw)
        tables["blocks"].append(
            dict(
                **level,
                n=len(keys),
                gm=gm(ratios),
                loss=loss(ratios),
                call_losses=sum(x > 1 for x in ratios),
                candidate_ns=x["total_ns"],
                control_ns=y["total_ns"],
                **{k[:-3] + "_ratio": gm([v]) for k, v in raw.items()},
            )
        )
    pooled = {
        f"pooled_{k[:-3]}": gm([Fraction(population[a][k], population[b][k])])
        for k in ("total_ns", *PERCENTILES)
    }
    boundary = {f"block_{k[:-3]}": gm(m[k] for m in metrics) for k in metrics[0]}
    tables["ratios"].append(dict(**schema, **summarize(blocks, levels), **boundary, **pooled))
    for i, key in enumerate(keys):
        ref = cell[0, key, a]
        tables["keys"].append(
            dict(
                **schema,
                key=key,
                candidate_route=ref["predicted_action"],
                control_route=cell[0, key, b]["predicted_action"],
                inner=ref["inner"],
                start=ref["start"],
                rows=ref["rows"],
                hidden_sensitive=ref["hidden_sensitive"],
                histograms=ref["histograms"],
                interior=ref["interior"],
                **summarize([[r[i]] for r in blocks], levels),
            )
        )


def additional(output, history):
    """Selected controls. Distinguish prior declines from unchanged narrow pages."""
    strata, matched = [], []
    for api, sweep in itertools.product(APIS, (0, 1)):
        cell = {
            (r["block"], r["key"], r["arm"]): r
            for r in history
            if r["api"] == api and r["sweep"] == sweep
        }
        for scope, names in (
            ("narrow", [k for k in BASES if k != "tightwide"]),
            ("prior_decline", ["tightwide"]),
        ):
            old = [s + "-" + k for s in ("random", "stress") for k in names]
            spec = dict(api=api, sweep=sweep, scope=scope)
            for pair in PAIRS:
                a, b = pair
                blocks, levels, left, right = [], [], [], []
                for block in BLOCKS:
                    u, v = (cell[block, old[0], arm] for arm in pair)
                    levels.append(
                        dict(block=block, lead=u["lead"], earlier=u["position"] < v["position"])
                    )
                    ratios = []
                    for key in old:
                        x, y = (cell[block, key, arm]["ns"] for arm in pair)
                        left.append(x)
                        right.append(y)
                        ratios.append(Fraction(x, y))
                    blocks.append(ratios)
                x, y = distribution(left), distribution(right)
                strata.append(
                    dict(
                        **spec,
                        pair=pair,
                        **summarize(blocks, levels),
                        candidate_ns=x["total_ns"],
                        control_ns=y["total_ns"],
                        **{
                            k[:-3] + "_ratio": gm([Fraction(x[k], y[k])])
                            for k in ("total_ns", *PERCENTILES)
                        },
                    )
                )
            # Identical answers for cross and stress, with leading ORDER fields exchanged.
            ratios = {arm: [] for arm in ARMS}
            for block, name in itertools.product(BLOCKS, names):
                for arm in ARMS:
                    u, v = (cell[block, section + "-" + name, arm] for section in ("cross", "stress"))
                    assert all(u[k] == v[k] for k in ("start", "rows", "body_bytes", "hidden_sensitive"))
                    assert u["inner"] > 128 and (v["inner"] > 128) == (scope == "prior_decline")
                    ratios[arm].append(Fraction(u["ns"], v["ns"]))
            matched.append(
                dict(
                    **spec,
                    n=len(ratios["A"]),
                    **{"cross_over_stress_" + arm: gm(values) for arm, values in ratios.items()},
                    **{
                        "relative_" + pair: gm(
                            x / y for x, y in zip(*[ratios[k] for k in pair], strict=True)
                        )
                        for pair in PAIRS
                    },
                )
            )
    output["prior"] = strata
    output["matched"] = matched


def decision(output):
    """Cutoffs apply to the registered six-decimal summaries."""
    primary = [r for r in output["ratios"] if r["section"] == "fresh" and r["pair"] == "CR"]
    shadow = [r for r in output["ratios"] if r["section"] == "fresh" and r["pair"] == "SR"]
    assert len(primary) == len(shadow) == 4
    target = all(
        r["gm"] < 0.9
        and max(r[k] for k in ("earlier", "later", "forward", "reverse", "omit_mirror_max")) < 1
        for r in primary
    ) and all(r["gm"] < 1 for r in shadow)
    unchanged = [
        (r["api"], r["sweep"], r["pair"], r["gm"])
        for r in output["prior"]
        if r["scope"] == "narrow" and r["pair"] in ("SC", "CR") and not 0.95 <= r["gm"] <= 1.05
    ]
    sham = [
        (r["api"], r["sweep"], r["section"], r["gm"])
        for r in output["ratios"]
        if r["pair"] == "SC" and not 0.95 <= r["gm"] <= 1.05
    ]
    tails = [
        (r["api"], r["sweep"], r["section"], r["pair"], r["pooled_p99"])
        for r in output["ratios"]
        if r["pooled_p99"] > 1.1
    ]
    return dict(
        primary=primary,
        meets_directional_target=target,
        unchanged_flags=unchanged,
        sham_flags=sham,
        pooled_p99_flags=tails,
    )


def reduce(history, workers):
    output = {name: [] for name in ("latency", "ratios", "keys", "blocks", "actions", "worker_ratios")}
    assert len(history) == 9216 and len(workers) == 96
    for api, sweep, section in itertools.product(APIS, (0, 1), SECTIONS):
        group = dict(api=api, sweep=sweep, section=section)
        cell = {
            (r["block"], r["key"], r["arm"]): r
            for r in history
            if all(r[k] == v for k, v in group.items())
        }
        assert len(cell) == 576
        keys = [section + "-" + name for name in BASES]
        population = {}
        for arm in ARMS:
            population[arm] = distribution(r["ns"] for r in cell.values() if r["arm"] == arm)
            assert population[arm]["n"] == 144
            output["latency"].append(dict(**group, arm=arm, **population[arm]))
        for pair in PAIRS:
            contrast(output, cell, keys, population, group, pair)
    procs = {(r["api"], r["block"], r["arm"]): r for r in workers}
    for api, block, pair in itertools.product(APIS, BLOCKS, PAIRS):
        a, b = (procs[api, block, arm] for arm in pair)
        item = dict(api=api, block=block, pair=pair)
        for k in ("peak_bytes", "wall_ns", "query_ns"):
            item["candidate_" + k] = a[k]
            item["control_" + k] = b[k]
            item[k + "_ratio"] = gm([Fraction(a[k], b[k])])
        output["worker_ratios"].append(item)
    output["losses"] = [r for r in output["actions"] if r["loss"]]
    output["block_losses"] = [r for r in output["blocks"] if r["loss"]]
    additional(output, history)
    return output, dict(
        study="rank-recovery-339-v1",
        timed_calls=len(history),
        workers=len(workers),
        **decision(output),
        slower_calls=len(output["losses"]),
        slower_blocks=len(output["block_losses"]),
        peak_bytes=max(w["peak_bytes"] for w in workers),
        caveat="Synthetic, repeated shapes. Sham S repeats C. Timed routes are predictions, verified separately.",
    )
