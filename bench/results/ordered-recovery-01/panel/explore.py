"""Supplementary diagnostics, kept out of the registered decision."""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product

from contrasts import PAIRS, distribution, gm
from evidence import APIS, ARMS, BLOCKS


def matrix(tables):
    """One line per matched request with explicit per-arm process and query clocks."""
    for phase in ("diagnostic", "timed"):
        groups = defaultdict(dict)
        for call in tables[phase]:
            key = call["block"], call["api"], call["ordinal"]
            assert call["arm"] not in groups[key]
            groups[key][call["arm"]] = call
        for (block, api, ordinal), calls in groups.items():
            assert set(calls) == set(ARMS)
            ref = calls["A"]
            assert all(call["key"] == ref["key"] for call in calls.values())
            prev = groups[block, api, ordinal - 1]["A"]["key"] if ordinal else ""
            fields = {k: ref[k] for k in ("lead", "sweep", "case_position", "key")}
            row = dict(phase=phase, block=block, api=api, ordinal=ordinal, **fields, previous=prev)
            for field in ("tag", "position", "predicted_action", "ns", "drop_ns"):
                for arm in ARMS:
                    row[arm + "_" + field] = calls[arm][field]
            yield row


def history(rows):
    """Match the same narrow query across mirrors, where its predecessor changes route under R."""
    for api, sweep in product(APIS, (0, 1)):
        group = [r for r in rows if r["phase"] == "timed" and r["api"] == api and r["sweep"] == sweep]
        cases = {(r["block"], r["key"]): r for r in group}
        assert len(cases) == 576

        def before(r):
            if not r["case_position"]:
                return None  # Exclude the first request of each sweep in either mirror.
            return cases[r["block"], r["previous"]]["R_predicted_action"]

        matched = []
        for (b, key), first in cases.items():
            if b % 2 or first["R_predicted_action"] != "rank":
                continue
            mirror = cases[b+1, key]
            labels = {before(first): first, before(mirror): mirror}
            if set(labels) == {"rank", "fallback"}:
                matched.append((labels["fallback"], labels["rank"]))
        assert len(matched) == 62
        result = dict(api=api, sweep=sweep, n=len(matched), keys=len({w["key"] for w, _ in matched}),
                      wide_first=sum(w["block"] < n["block"] for w, n in matched))
        ratios = {}
        for arm in ARMS:
            field = arm + "_ns"
            ratios[arm] = [Fraction(wide[field], narrow[field]) for wide, narrow in matched]
            result["after_wide_over_after_narrow_" + arm] = gm(ratios[arm])
        for u, v in PAIRS:
            relative = [x / y for x, y in zip(ratios[u], ratios[v], strict=True)]
            result["relative_" + u + v] = gm(relative)
            if u + v in ("CR", "SC"):
                for i, label in enumerate(("wide_first", "wide_second")):
                    selected = [r for r, (w, _) in zip(relative, matched, strict=True) if w["block"] % 2 == i]
                    result[label + "_" + u + v] = gm(selected)
        yield result


def sensitivity(tables):
    """Take out each shape for the GM and each mirrored pair for the pooled tail."""
    groups = defaultdict(list)
    for r in tables["actions"]:
        groups[r["api"], r["sweep"], r["section"], r["pair"]].append(r)
    for (api, sweep, panel, pair), rows in groups.items():
        assert len(rows) == 144
        ratios = [Fraction(r["candidate_ns"], r["control_ns"]) for r in rows]
        keys = Counter(r["key"] for r in rows)
        assert len(keys) == 12 and set(keys.values()) == {12}
        omitted = [gm(q for q, r in zip(ratios, rows, strict=True) if r["key"] != key) for key in keys]
        tails = []
        for omit in range(6):
            subset = [r for r in rows if r["block"] // 2 != omit]
            a, b = [distribution(r[k] for r in subset)["p99_ns"] for k in ("candidate_ns", "control_ns")]
            tails.append(gm([Fraction(a, b)]))
        worst = rows[ratios.index(max(ratios))]
        yield dict(api=api, sweep=sweep, section=panel, pair=pair,
                   omit_shape_gm_min=min(omitted), omit_shape_gm_max=max(omitted),
                   omit_mirror_p99_min=min(tails), omit_mirror_p99_max=max(tails),
                   max_ratio_key=worst["key"], max_ratio_block=worst["block"], max_ratio=worst["ratio"])
