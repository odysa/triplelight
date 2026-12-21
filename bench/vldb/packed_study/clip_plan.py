"""Register reciprocal POS transfers, physical expectations and a balanced processing study."""
from functools import lru_cache
from hashlib import sha256
from itertools import combinations, product
import json

from overlap_collect import FIXED
from overlap_graph import CACHES, DRIVERS, FLAGS, TARGETS, Layout, oracle, registration
from role_checks import require
from role_release import digest


# Pair reader, many-way reader, extent control, retention policy.
ARMS = {
    "cursor": ("fence", "window", "cursor", "immediate"),
    "words": ("fence", "window", "words", "immediate"),
    "feedback": ("fence", "feedback", "words", "immediate"),
    "carry": ("carry", "carry", "words", "immediate"),
    "progressive": ("progressive", "progressive", "off", "immediate"),
    "combined": ("progressive", "progressive", "coverage", "immediate"),
    "second": ("progressive", "progressive", "coverage", "second"),
    "rank": ("progressive", "progressive", "coverage", "rank"),
}
PANELS = ("same", "cross")
STAGES = ("first", "four")


def options(arm, diagnostic):
    pair, multi, extension, admission = ARMS[arm]
    flags = dict(FLAGS, TL_PACKED_FILTER=pair, TL_PACKED_MULTI=multi,
                 TL_PACKED_TAIL="reuse", TL_PACKED_OVERLAP=extension, TL_PACKED_REUSE=admission)
    if not diagnostic:
        del flags["TL_PACKED_TRACE"]
        del flags["TRIPLELIGHT_TRACE_BLOCK_CACHE"]
    return flags


def requests(graph, previous):
    """Geometric classification before driver batching or any measured execution."""
    for arity in (1, 2):
        for base, rest in product(DRIVERS, combinations(TARGETS, arity)):
            names = (base, *sorted(rest, key=lambda k: (len(TARGETS[k]), k)))
            if base == "floor" or names in previous:
                continue
            sides = [graph.lists[k] for k in names]
            low = max(s.values[0] for s in sides)
            high = min(s.values[-1] for s in sides)
            live = frozenset(x for x in sides[0].values if low <= x <= high)
            if live:
                yield names, (live, sides[1].words(live))


def transfers(graph, previous):
    supply = dict(requests(graph, previous))
    grouped = {}
    for x, y in combinations(sorted(supply), 2):
        if len(x) != len(y) or x[0] == y[0] or x[1] != y[1]:
            continue
        left, a = supply[x]
        right, b = supply[y]
        if left == right:
            continue
        kind = "equal" if a == b else "nested" if a < b or b < a else "crossing" if a & b else "apart"
        seed = "coverage.v1/" + ",".join(x) + "/" + ",".join(y)
        row = sha256(seed.encode()).hexdigest(), x, y, (len(a), len(a & b), len(b))
        grouped.setdefault((kind, len(x)), []).append(row)
    require(len(grouped) == 8, "missing shape")
    for (kind, arity), rows in sorted(grouped.items()):
        for _, x, y, spans in sorted(rows)[:arity-1]:
            yield dict(kind=kind, a=x, b=y, spans=spans)
            yield dict(kind=kind, a=y, b=x, spans=spans[::-1])


def panels(graph):
    original = registration()
    require(digest(original) == FIXED, "changed original registration")
    names = [tuple(q["names"]) for q in original["queries"]]
    cases = dict(same=[dict(kind="same", a=x, b=x) for x in names],
                 cross=list(transfers(graph, set(names))))
    require(all(len(rows) == 24 for rows in cases.values()), "wrong panel")
    return cases


def schedule():
    for cache, panel, i, arm in product(CACHES, PANELS, range(24), ARMS):
        yield ["diagnostic", cache, panel, arm, i]
    arms = list(ARMS)
    cells = list(product(CACHES, PANELS, STAGES))
    for block in range(len(arms)):
        order = arms[block:] + arms[:block]
        for cache, panel, stage in cells[block:] + cells[:block]:
            for arm in order:
                yield [stage, cache, panel, arm, block]


def pairs(cases, job):
    stage, _, panel, _, k = job
    rows = cases[panel]
    return rows[k:k+1] if stage == "diagnostic" else rows[k:] + rows[:k]


@lru_cache(maxsize=1)
def fixed():
    from clip_price import expectations
    graph = Layout()
    cases = panels(graph)
    jobs = list(schedule())
    names = sorted({r[side] for rows in cases.values() for r in rows for side in ("a", "b")})
    expected = expectations(graph, cases)
    plan = dict(original=FIXED, oracle=[oracle(keys) for keys in names], cases=cases,
                diagnostic={a: options(a, True) for a in ARMS},
                processing={a: options(a, False) for a in ARMS},
                jobs=jobs, forecast=digest(expected))
    return json.loads(json.dumps(plan)), expected


if __name__ == "__main__":
    print(json.dumps(fixed()[0], indent=2, sort_keys=True))
