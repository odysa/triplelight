"""Ordered workloads for cross-query reuse of checked target ranks."""
from plan import MODES, packed

POLICIES = {
    "main": {},
    "off": {},
    "posting": packed(),
    "adaptive": packed(FILTER="adaptive", MULTI="adaptive"),
    "feedback": packed(FILTER="fence", MULTI="feedback"),
    "carry": packed(FILTER="carry", MULTI="carry"),
    "progressive": packed(FILTER="progressive", MULTI="progressive"),
    "gallop": packed(FILTER="progressive", MULTI="progressive", SEARCH="gallop"),
}
PROLOGUE = ("01-dense", "03-strided", "04-disjoint", "05-three",
            "16-sparse-pair", "17-mixed", "19-skew-sparse")
MULTI = ("25-cluster", "26-scatter", "27-parity", "28-repeated", "29-reverse",
         "30-early-empty", "31-reorder", "32-late-empty", "33-heavy", "34-eight", "35-emit")
SINGLE = ("03-strided", "13-sparse", "14-skew", "15-tiny", "20-scattered", "21-clustered",
          "22-half", "23-reverse", "24-misses")
ISOLATED = ("20-scattered", "21-clustered", "26-scatter", "30-early-empty", "31-reorder", "34-eight")
WORKLOADS = {
    **{q: (q,) for q in ISOLATED},
    "pairs": SINGLE,
    "ascending": MULTI,
    "descending": MULTI[::-1],
    "primed": MULTI,
}


def schedule():
    """Mirror arms within a fixed workload, preserving the same query order in both turns."""
    arms = tuple(POLICIES)
    for m, mode in enumerate(MODES):
        for i, group in enumerate(WORKLOADS):
            first = (m + i) % len(arms)
            order = arms[first:] + arms[:first]
            for turn, sequence in enumerate((order, order[::-1])):
                for arm in sequence:
                    yield dict(mode=mode, group=group, turn=turn, arm=arm)


def diagnostics():
    for group in WORKLOADS:
        for arm in ("adaptive", "feedback", "carry", "progressive", "gallop"):
            yield group, arm


def calls(group, runs):
    if group == "primed":
        for query in PROLOGUE:
            yield -1, query
    for cycle in range(runs + 1):
        for query in WORKLOADS[group]:
            yield cycle, query
