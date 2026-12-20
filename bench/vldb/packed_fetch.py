#!/usr/bin/env python3
"""Check exact and bounded overread plans against identical frame demand."""

from collections import Counter
from packed_search import aligned, main, require


POLICIES = ("off", "exact", "twice", "quad")


def grouped(traces):
    """Require the same requested ranks and the monotone price tradeoff."""
    data = [{k[6:]: v for k, v in t.items() if k.startswith("fetch.")} for t in traces]
    if not any(data):
        return {}
    require(not data[0], "disabled read grouping dispatched")
    row = {}
    before = None
    for label, factor, record in zip(POLICIES[1:], (1, 2, 4), data[1:], strict=True):
        batches = record.pop(label, 0)
        require(batches > 0 and set(record) == {"requested", "payload", "contiguous", "calls",
                                               "fetched", "allowance"}, "different read methods")
        requested, payload = record["requested"], record["payload"]
        calls, size, exact = record["calls"], record["fetched"], record["contiguous"]
        require(batches <= calls <= exact <= requested <= traces[0]["frames.visits"]
                and payload <= size <= payload + record["allowance"] <= factor * payload,
                "read plan exceeds budget")
        if factor == 1:
            require(calls == exact and size == payload, "inexact control")
            row.update(requested=requested, payload=payload, contiguous=exact, batches=batches)
        else:
            require((requested, payload, exact, batches) ==
                    (row["requested"], row["payload"], row["contiguous"], row["batches"]),
                    "logical demand changed")
            require(calls <= before[0] and size >= before[1], "nonmonotone weighted optimum")
        row[label + "_calls"] = calls
        row[label + "_bytes"] = size
        before = calls, size
    return row


def analyze(arms):
    active, incomplete, changed = aligned(arms, "fetch.")
    totals = Counter(completed=len(active) + len(changed))
    measured = {}
    for case, records in active.items():
        row = grouped(records)
        if not row:
            continue
        measured[case] = row
        totals.update(row)
        for label in POLICIES[2:]:
            totals[label + "_saved_calls"] += row[label + "_calls"] < row["exact_calls"]
    return dict(totals=totals, by_query=measured, incomplete=incomplete, changed_dispatch=changed)


if __name__ == "__main__":
    main(__doc__, factor="fetch", methods=POLICIES, measure=analyze)
