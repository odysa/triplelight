"""Preregister a crossed storage × access × traversal experiment."""
from itertools import product

PRIMARY = "weighted-count"
MODES = ("ids", "owned", "http")
CROSS = ("intersection-count", "star-count", "path-count", PRIMARY)
ACCESS = dict(TL_PACKED_TAIL="full", TL_PACKED_SOURCE="all", TL_PACKED_LAYOUT="adaptive",
              TL_PACKED_BORROW="1", TL_PACKED_GAPS="words", TL_REPR_INTERSECT="packed")
PRODUCT = dict(TL_CRJ="paired", TL_CRJ_SWEEP="auto", TL_CRJ_FACTOR="two_matched",
               TL_FACTOR_COUNT="factor", TL_CRJ_FRAME="project-carry")
INTEGRATED = ACCESS | PRODUCT
SHARE = dict(TL_SHARED_POS="share", TL_POS_CALL_BYTES="64")
ADAPTIVE = dict(TL_ADAPTIVE="all")
COMPACT = SHARE | ADAPTIVE | dict(TL_TERM_PACK="iri", TL_BUILD_RUNS="packed")
BUILD = {
    "main": {}, "control": {}, "shared": SHARE, "adaptive": ADAPTIVE,
    "both": SHARE | ADAPTIVE, "dict": SHARE | ADAPTIVE | dict(TL_TERM_PACK="iri"),
    "directory": SHARE | ADAPTIVE | dict(TL_PACK_FENCES="1"),
    "fences": COMPACT | dict(TL_PACK_FENCES="1"),
    "runs": dict(TL_BUILD_RUNS="packed"), "compact": COMPACT,
}


def policies():
    # Explicit cells still carry input weights. They do not retire entire
    # groups of unseen cells. The row arm disables weighted input as well.
    yield "default", {}
    yield "rows", dict(TL_CRJ="paired")
    for access, implicit in product(("cursor", "packed"), (False, True)):
        switches = (ACCESS if access == "packed" else dict(TL_REPR_INTERSECT="cursor"))
        yield f"{access}-{'product' if implicit else 'cells'}", (
            switches | PRODUCT if implicit else switches | PRODUCT | dict(TL_CRJ_FACTOR="cells"))
    for mode in ("forward", "reverse", "heuristic", "independent", "cover", "cover-reverse",
                 "paired", "meeting", "auto"):
        yield ("path-auto" if mode == "auto" else mode), INTEGRATED | dict(TL_CRJ=mode, TL_CRJ_FACTOR="cells", TL_CRJ_SWEEP="row")
    for strategy in ("retire", "hub", "matching", "two", "two_matched"):
        yield strategy, INTEGRATED | dict(TL_CRJ_FACTOR=strategy, TL_CRJ_SWEEP="row")
    for strategy in ("two_matched", "contact", "contact-live", "contact-groups", "contact-retire"):
        yield f"meet-{strategy}", INTEGRATED | dict(TL_CRJ="meeting", TL_CRJ_FACTOR=strategy)
    yield "column", INTEGRATED | dict(TL_CRJ_SWEEP="column")
    yield "strips", INTEGRATED | dict(TL_CRJ_FACTOR="two", TL_CRJ_STRIP="32", TL_CRJ_STRIP_RETIRE="1")
    yield "small", INTEGRATED | dict(TL_PACKED_MIN_ROWS="32")
    yield "no-frame", {k: v for k, v in INTEGRATED.items() if k != "TL_CRJ_FRAME"}
    yield "no-gaps", {k: v for k, v in INTEGRATED.items() if k != "TL_PACKED_GAPS"}
    for rule in ("auto", "calibrated", "adaptive", "cardinality"):
        yield f"price-{rule}", INTEGRATED | dict(TL_REPR_INTERSECT=rule)
    yield "auto", INTEGRATED | dict(TL_CRJ_FACTOR="two_matched", TL_FACTOR_COUNT="auto",
                                   TL_REPR_INTERSECT="calibrated")


# Distinguish the CRJ-only switch from the composite policy.
POLICIES = dict(policies())
ALL = "all"
PANEL = {
    "reference": [("main", "default", ALL), ("control", "default", ALL),
                  ("compact", "default", ALL), ("compact", "packed-product", ALL),
                  ("compact", "auto", ALL)],
    "cross": [(layout, f"{access}-{shape}", CROSS)
              for layout, access, shape in product(("control", "compact"), ("cursor", "packed"),
                                                    ("cells", "product"))],
    "paths": [("compact", policy, (PRIMARY,)) for policy in (
        "rows", "forward", "reverse", "heuristic", "independent", "cover", "cover-reverse",
        "paired", "meeting", "path-auto", "retire", "hub", "matching", "two", "two_matched",
        "column", "strips", "no-frame", "packed-product")],
    "contact": [("compact", policy, (PRIMARY,)) for policy in (
        "packed-product", "meet-two_matched", "meet-contact", "meet-contact-live", "meet-contact-groups",
        "meet-contact-retire")],
    "pricing": [("compact", policy, CROSS) for policy in (
        "cursor-product", "packed-product", "no-gaps", "price-auto", "price-calibrated",
        "price-adaptive", "price-cardinality", "small", "auto")],
    "storage": [(k, "default" if k == "main" else "packed-product", CROSS) for k in BUILD],
    "throughput": [("main", "default", (PRIMARY,)), ("control", "default", (PRIMARY,)),
                   ("compact", "packed-product", (PRIMARY,)), ("compact", "auto", (PRIMARY,))],
}


def campaign(panels, modes, runs, cases, clients, iterations, diagnostics):
    """One build of each layout per half. Reverse process order in half two."""
    builds = list(dict.fromkeys(b for p in panels for b, _, _ in PANEL[p]))
    selected = {}
    bursts = {}
    for panel in panels:
        for layout, policy, subset in PANEL[panel]:
            if panel == "throughput":
                bursts[layout, policy] = clients
                continue
            queries = selected.setdefault((layout, policy), [])
            for q in cases if subset == ALL else subset:
                if q not in queries:
                    queries.append(q)
    launches = []
    for (layout, policy), queries in selected.items():
        launches.extend(dict(kind="latency", layout=layout, policy=policy, queries=queries,
                             mode=mode, repeats=runs) for mode in modes)
    for (layout, policy), counts in bursts.items():
        launches.extend(dict(kind="throughput", layout=layout, policy=policy, queries=[PRIMARY],
                             mode=mode, clients=n, repeats=iterations) for mode, n in product(modes, counts))
    for half in (0, 1):
        for layout in reversed(builds) if half else builds:
            yield dict(half=half, kind="build", layout=layout)
        for launch in reversed(launches) if half else launches:
            yield dict(half=half, **launch)
    if diagnostics:
        for key, queries in selected.items():
            layout, policy = key
            if layout != "main":
                yield dict(half=1, kind="probe", layout=layout, policy=policy, queries=queries,
                           mode="ids", repeats=1)


def requests(launch):
    """Each position has one terminal record, including explicitly missed work."""
    kind = launch["kind"]
    if kind == "throughput":
        for client in range(launch["clients"]):
            for iteration in range(launch["repeats"]):
                yield dict(query=PRIMARY, cache="warm", repeat=iteration, client=client)
    elif kind in ("latency", "probe"):
        if kind == "latency":
            yield dict(query=PRIMARY, cache="cold-open", repeat=0)
        queries = launch["queries"][::-1] if launch["half"] else launch["queries"]
        for iteration in range(launch["repeats"]):
            for q in queries:
                yield dict(query=q, cache="warm" if kind == "latency" else "probe", repeat=iteration)
