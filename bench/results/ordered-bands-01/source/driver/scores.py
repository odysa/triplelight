"""One complete 60-block campaign. No cross-API pooling or timing exclusions."""

import itertools
import math
from fractions import Fraction

from panel import APIS, ARMS, BLOCKS, CONTRASTS, PRIMARY, SECONDARY


SUBSETS = {
    "primary": dict(
        legal=PRIMARY[::2], declined=PRIMARY[1::2], overall=PRIMARY,
        nonuniform=PRIMARY[:4], nonuniform_legal=PRIMARY[:4:2], nonuniform_declined=PRIMARY[1:4:2],
    ),
    "secondary": dict(legal=SECONDARY[::2], declined=SECONDARY[1::2], overall=SECONDARY),
}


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


def describe(ratios, candidate):
    assert len(ratios) == len(candidate) == len(BLOCKS)
    mirrors = [x * y for x, y in zip(ratios[::2], ratios[1::2], strict=True)]
    earlier = [v for i, v in enumerate(ratios) if candidate[i]["earlier"]]
    later = [v for i, v in enumerate(ratios) if not candidate[i]["earlier"]]
    ids = [v for i, v in enumerate(ratios) if candidate[i]["lead"] == "ids"]
    http = [v for i, v in enumerate(ratios) if candidate[i]["lead"] == "http"]
    assert len(earlier) == len(later) == len(ids) == len(http) == len(mirrors) == 30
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
        **{f"mirror{i}": gm(ratios[2 * i : 2 * i + 2]) for i in range(30)},
    )


def contrast(tables, cells, api, sweep, cohort, pair, subset, keys):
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
            cohort=cohort,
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
                nonuniform=x["nonuniform"],
                case_position=x["case_position"],
                expected_candidate=x["expected_action"],
                expected_control=y["expected_action"],
            )
        records.append(record)
    summary = dict(api=api, sweep=sweep, cohort=cohort, subset=subset, pair=pair, **describe(ratios, records))
    if case:
        tables["actions"].extend(records)
        tables["keys"].append(dict(**summary, key=keys[0], profile=records[0]["profile"]))
    else:
        tables["blocks"].extend(records)
        tables["ratios"].append(summary)
    return ratios


def interactions(tables, api, sweep, cohort, pair, values):
    # Only a matched legal / crossing exchange defines this quotient.
    if cohort == "primary":
        legal, late = "nonuniform_legal", "nonuniform_declined"
    else:
        legal, late = "legal", "declined"
    profiles = [("matched", legal, late)]
    for key in SUBSETS[cohort][late]:
        profiles.append((key[:-4], key[:-4] + "ok", key))
    for name, admitted, crossing in profiles:
        x, y = values[admitted], values[crossing]
        ratios = [a / b for a, b in zip(x, y, strict=True)]
        tables["interaction"].append(
            dict(
                api=api,
                sweep=sweep,
                pair=pair,
                cohort=cohort,
                profile=name,
                gm_legal=gm(x),
                gm_late=gm(y),
                gm=gm(ratios),
                faster=sum(q < 1 for q in ratios),
                slower=sum(q > 1 for q in ratios),
                **{f"block{i}": gm([ratio]) for i, ratio in enumerate(ratios)},
            )
        )


def calibration(api, sweep, cohort, contrasts):
    """Compare to both weighted controls without picking a faster baseline."""
    for subset, sham in contrasts["ST"].items():
        spread = [max(q, 1 / q) for q in sham]
        for arm in ("B", "D", "Z"):
            t, s = contrasts[arm + "T"][subset], contrasts[arm + "S"][subset]
            assert all(x == y * z for x, y, z in zip(t, s, sham, strict=True))
            faster = sum(max(x, y) < 1 for x, y in zip(t, s, strict=True))
            slower = sum(min(x, y) > 1 for x, y in zip(t, s, strict=True))
            yield dict(
                api=api, sweep=sweep, cohort=cohort, arm=arm,
                subset="individual" if subset not in SUBSETS[cohort] else subset,
                key=subset if subset not in SUBSETS[cohort] else "",
                gm_over_t=gm(t), gm_over_s=gm(s), gm_s_over_t=gm(sham),
                gm_weighted_spread=gm(spread),
                faster_than_both=faster, slower_than_both=slower,
                between_or_tied=len(sham) - faster - slower,
            )


def process_summary(workers):
    processes = {(r["api"], r["block"], r["arm"]): r for r in workers}
    assert len(processes) == len(workers) == 600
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
    assert len(cells) == len(history) == 14400
    assert all(type(r["ns"]) is int and r["ns"] > 0 for r in history)
    tables = dict(
        latency=[], key_latency=[], blocks=[], actions=[], ratios=[], keys=[], interaction=[],
        worker_ratios=list(process_summary(workers)), calibration=[],
    )
    for api, sweep, cohort in itertools.product(APIS, (0, 1), SUBSETS):
        groups = SUBSETS[cohort]
        for label, keys in groups.items():
            for arm in ARMS:
                durations = {
                    key: [cells[api, sweep, b, key, arm]["ns"] for b in BLOCKS] for key in keys
                }
                point = dict(api=api, sweep=sweep, cohort=cohort, subset=label, arm=arm)
                times = itertools.chain.from_iterable(durations.values())
                tables["latency"].append(dict(**point, **distribution(times)))
                if label in ("legal", "declined"):
                    for key, values in durations.items():
                        tables["key_latency"].append(dict(**point, key=key, **distribution(values)))
        contrasts = {}
        for pair in CONTRASTS:
            values = {}
            for label, keys in groups.items():
                args = tables, cells, api, sweep, cohort, pair, label
                values[label] = contrast(*args, keys)
                if label in ("legal", "declined"):
                    for key in keys:
                        values[key] = contrast(*args, (key,))
            interactions(tables, api, sweep, cohort, pair, values)
            contrasts[pair] = values
        tables["calibration"].extend(calibration(api, sweep, cohort, contrasts))
    assert len(tables["actions"]) == 28800 and len(tables["blocks"]) == 21600
    tables["losses"] = [r for r in tables["actions"] if r["loss"]]
    tables["block_losses"] = [r for r in tables["blocks"] if r["loss"]]

    def subset(cohort, label, pairs):
        return [
            {k: v for k, v in r.items() if not k.startswith("mirror")}
            for r in tables["ratios"]
            if r["pair"] in pairs and r["cohort"] == cohort and r["subset"] == label
        ]

    summary = dict(
        primary=subset("primary", "nonuniform_declined", ("BT",))
        + subset("primary", "nonuniform", ("DB",)),
        matched=subset("primary", "nonuniform_declined", ("BZ", "ST"))
        + subset("primary", "nonuniform", ("DT", "ST")),
        secondary=subset("secondary", "overall", ("BT", "DB", "DT", "BZ", "ST")),
        all_contrast_losses=len(tables["losses"]),
        slower_block_totals=len(tables["block_losses"]),
        workers=len(workers),
        responses=len(history),
        rows=sum(r["rows"] for r in history),
        body_bytes=sum(r["body_bytes"] for r in history),
    )
    return tables, summary
