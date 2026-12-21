"""Frozen comparisons for the integrated join and physical-layout study."""

VERSION = 1
ITEMS = 262144
TRIPLES = 1402467
SOURCE = "4778d7f3f59367abd58ac399135bc89b9bbdaf2f40b20c791a50254c2ea58aff"
STORES = ("main", "control", "shared", "adaptive", "combined")
MODES = ("ids", "http")
LIMITS = dict(builders=4, interval=10, build_memory=256, runs=7, timeout=30, grace=2,
              startup_timeout=60, memory_mb=1024, cache_mb=6144, max_rows=100000,
              max_bytes=33554432)
FRAME_WINDOWS = 64


def packed(tail="full", **switches):
    policy = {"TAIL": tail, "LAYOUT": "adaptive", **switches}
    return {"TL_PACKED_" + key: value for key, value in policy.items()}


INTEGRATED = packed(BGP="adaptive", ORDER="pair", FILTER="hybrid", MULTI="adaptive",
                    BORROW="1", SEARCH="gallop", FETCH="twice")
CARRY = dict(FILTER="carry", MULTI="carry")
POLICIES = {
    "main": ("main", {}),
    "off": ("control", {}),
    "on": ("control", INTEGRATED),
    **{name + suffix: (name, policy)
       for name in STORES[2:] for suffix, policy in (("-off", {}), ("-on", INTEGRATED))},
    **{mode: ("control", packed(mode)) for mode in ("decoded", "stream", "reuse", "full")},
    "plain": ("control", {"TL_PACKED_BGP": "plain"}),
    "seed": ("control", packed(BGP="adaptive")),
    "pair": ("control", packed(BGP="adaptive", ORDER="pair")),
    "fence": ("control", packed("stream", FILTER="fence", MULTI="feedback")),
    "carry": ("control", packed("stream", **CARRY)),
    **{search: ("control", packed("stream", SEARCH=search, **CARRY))
       for search in ("resume", "gallop")},
    **{fetch: ("control", packed("stream", SEARCH="gallop", FETCH=fetch, **CARRY))
       for fetch in ("exact", "twice", "quad")},
}
PANELS = {
    "joint": (["01-dense", "20-scattered", "seed-hidden", "31-reorder", "35-emit"],
              ["main", "off", "on", "shared-off", "shared-on",
               "adaptive-off", "adaptive-on", "combined-off", "combined-on"]),
    "posting": (["01-dense", "03-strided", "16-sparse-pair", "19-skew-sparse"],
                ["main", "off", "decoded", "stream", "reuse", "full"]),
    "seed": (["seed-hidden", "seed-mixed", "seed-slice"],
             ["main", "off", "plain", "full", "seed", "pair"]),
    "seek": (["13-sparse", "20-scattered", "31-reorder", "34-eight"],
             ["stream", "fence", "carry", "resume", "gallop", "exact", "twice", "quad"]),
}


def sessions():
    """Rotate the first arm by query and interface, then mirror the full arm order."""
    for m, mode in enumerate(MODES):
        for panel, (names, arms) in PANELS.items():
            for index, query in enumerate(names):
                start = (index + m) % len(arms)
                order = arms[start:] + arms[:start]
                for turn, sequence in enumerate((order, order[::-1])):
                    for arm in sequence:
                        yield dict(panel=panel, mode=mode, query=query, arm=arm, turn=turn)
