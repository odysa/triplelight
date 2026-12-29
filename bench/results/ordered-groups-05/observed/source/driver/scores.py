"""One complete 24-block campaign. No cross-API pooling or timing exclusions."""

import itertools
import math
from fractions import Fraction

from panel import APIS, ARMS, BLOCKS, CONTRASTS, TIMED


SUBSETS = {"legal": TIMED[::2], "late": TIMED[1::2], "overall": TIMED}


def gm(values):
    """Round a geometric mean of exact positive ratios to 6 places, ties to even."""
    ratios = list(values)
    assert ratios and min(ratios) > 0
    n, scale = len(ratios), 10**6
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


def describe(ratios, candidate):
    assert len(ratios) == len(candidate) == len(BLOCKS)
    mirrors = [x * y for x, y in zip(ratios[::2], ratios[1::2], strict=True)]
    earlier = [v for i, v in enumerate(ratios) if candidate[i]["earlier"]]
    later = [v for i, v in enumerate(ratios) if not candidate[i]["earlier"]]
    ids = [v for i, v in enumerate(ratios) if candidate[i]["lead"] == "ids"]
    http = [v for i, v in enumerate(ratios) if candidate[i]["lead"] == "http"]
    assert len(earlier) == len(later) == len(ids) == len(http) == len(mirrors) == 12
    return dict(
        paired_blocks=len(ratios),
        gm=gm(ratios),
        faster=sum(q < 1 for q in ratios),
        slower=sum(q > 1 for q in ratios),
        ties=ratios.count(1),
        gm_earlier=gm(earlier),
        gm_later=gm(later),
        gm_ids_first=gm(ids),
        gm_http_first=gm(http),
        gm_forward=gm(ratios[::2]),
        gm_reverse=gm(ratios[1::2]),
        mirror_faster=sum(q < 1 for q in mirrors),
        mirror_slower=sum(q > 1 for q in mirrors),
        **{f"mirror{i}": gm(ratios[2 * i : 2 * i + 2]) for i in range(12)},
    )


def contrast(tables, cells, api, sweep, pair, subset, keys):
    case = len(keys) == 1
    a, b = pair
    ratios, records = [], []
    for block in BLOCKS:
        left = [cells[api, sweep, block, key, a] for key in keys]
        right = [cells[api, sweep, block, key, b] for key in keys]
        for u, v in zip(left, right, strict=True):
            assert u["lead"] == v["lead"] and u["case_position"] == v["case_position"]
        x, y = left[0], right[0]
        numerator = sum(r["ns"] for r in left)
        denominator = sum(r["ns"] for r in right)
        ratio = Fraction(numerator, denominator)
        ratios.append(ratio)
        record = dict(
            api=api,
            sweep=sweep,
            subset=subset,
            pair=pair,
            block=block,
            lead=x["lead"],
            candidate_position=x["position"],
            control_position=y["position"],
            earlier=int(x["position"] < y["position"]),
            candidate_ns=numerator,
            control_ns=denominator,
            ratio=gm([ratio]),
            loss=int(ratio > 1),
        )
        if case:
            record.update(
                key=keys[0],
                profile=x["profile"],
                case_position=x["case_position"],
                expected_candidate=x["expected_action"],
                expected_control=y["expected_action"],
            )
        records.append(record)
    summary = dict(api=api, sweep=sweep, subset=subset, pair=pair, **describe(ratios, records))
    if case:
        tables["actions"].extend(records)
        tables["keys"].append(dict(**summary, key=keys[0], profile=records[0]["profile"]))
    else:
        tables["blocks"].extend(records)
        tables["ratios"].append(summary)
    return ratios


def interactions(tables, api, sweep, pair, values):
    comparisons = [(u[:-2], u, v) for u, v in zip(TIMED[::2], TIMED[1::2], strict=True)]
    for name, legal, late in [("overall", "legal", "late"), *comparisons]:
        x, y = values[legal], values[late]
        ratios = [a / b for a, b in zip(x, y, strict=True)]
        tables["interaction"].append(
            dict(
                api=api,
                sweep=sweep,
                pair=pair,
                profile=name,
                gm_legal=gm(x),
                gm_late=gm(y),
                gm=gm(ratios),
                faster=sum(q < 1 for q in ratios),
                slower=sum(q > 1 for q in ratios),
                **{f"block{i}": gm([ratio]) for i, ratio in enumerate(ratios)},
            )
        )


def process_summary(workers):
    processes = {(r["api"], r["block"], r["arm"]): r for r in workers}
    assert len(processes) == len(workers) == 192
    for api, pair in itertools.product(APIS, CONTRASTS):
        a, b = pair
        row = dict(api=api, pair=pair)
        for metric in ("peak_bytes", "wall_ns", "query_ns"):
            ratios = [
                Fraction(processes[api, i, a][metric], processes[api, i, b][metric]) for i in BLOCKS
            ]
            row["gm_" + metric] = gm(ratios)
            row["higher_" + metric] = sum(q > 1 for q in ratios)
        yield row


def reduce(history, workers):
    cells = {(r["api"], r["sweep"], r["block"], r["key"], r["arm"]): r for r in history}
    assert len(cells) == len(history) == 2304
    assert all(r["selected"] == 1 and type(r["ns"]) is int and r["ns"] > 0 for r in history)
    tables = dict(
        latency=[], key_latency=[], blocks=[], actions=[], ratios=[], keys=[], interaction=[],
        worker_ratios=list(process_summary(workers)),
    )
    for api, sweep in itertools.product(APIS, (0, 1)):
        for label, keys in SUBSETS.items():
            for arm in ARMS:
                durations = {
                    key: [cells[api, sweep, b, key, arm]["ns"] for b in BLOCKS] for key in keys
                }
                point = dict(api=api, sweep=sweep, subset=label, arm=arm)
                times = itertools.chain.from_iterable(durations.values())
                tables["latency"].append(dict(**point, **distribution(times)))
                if label != "overall":
                    for key, values in durations.items():
                        tables["key_latency"].append(dict(**point, key=key, **distribution(values)))
        for pair in CONTRASTS:
            values = {}
            for label, keys in SUBSETS.items():
                values[label] = contrast(tables, cells, api, sweep, pair, label, keys)
                if label != "overall":
                    for key in keys:
                        values[key] = contrast(tables, cells, api, sweep, pair, label, (key,))
            interactions(tables, api, sweep, pair, values)
    assert len(tables["actions"]) == 3456 and len(tables["blocks"]) == 1728
    tables["losses"] = [r for r in tables["actions"] if r["loss"]]
    tables["block_losses"] = [r for r in tables["blocks"] if r["loss"]]

    def legal(pair):
        return [r for r in tables["ratios"] if r["pair"] == pair and r["subset"] == "legal"]

    summary = dict(
        primary=legal("XV"),
        practical=legal("XF"),
        against_sham=legal("XS"),
        sham=legal("SV"),
        all_contrast_losses=len(tables["losses"]),
        slower_block_totals=len(tables["block_losses"]),
        workers=len(workers),
        responses=len(history),
        rows=sum(r["rows"] for r in history),
        body_bytes=sum(r["body_bytes"] for r in history),
    )
    return tables, summary
