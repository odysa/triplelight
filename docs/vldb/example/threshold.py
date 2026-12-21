"""Follow-up threshold test after the three-list decline on the tiny examples."""

import json
from pathlib import Path
import sys

from ..role_costs import require
from .integrated import (
    HERE, LAYOUTS, ORDER, POLICIES, REGISTRATION, as_json, checksum, graphs, tasks,
)

LENGTHS = (31, 32, 511, 512, 513)
CASES = {"cursor": POLICIES["cursor"], "packed": POLICIES["packed"],
         "floor32": POLICIES["packed"] | {"TL_PACKED_MIN_ROWS": "32"}}
PIN = HERE / "threshold.json"


def fixtures():
    for name, (raw, graph) in graphs().items():
        query, answers = tasks(graph)["weighted"]
        b = sum(p == "b" for _, p, _ in graph)
        for n in LENGTHS:
            decoys = [(f"pad-{p}-{i:04d}", p, p.upper()) for p in "abc" for i in range(n-b)]
            padding = "".join(f"<urn:{s}> <urn:{p}> <urn:{t}> .\n" for s, p, t in decoys)
            data = raw + padding.encode()
            full = graph | set(decoys)
            require(tasks(full)["weighted"] == (query, answers), "changed result")
            lengths = [sum(pred == p for _, pred, _ in full) for p in "abc"]
            require(min(lengths) == n, "wrong shortest list")
            yield f"{name}-{n}", data, query, dict(input=checksum(data), lengths=lengths,
                                                   count=len(answers), size=len(full))


def registration():
    return dict(original=checksum(REGISTRATION.read_bytes()), cases=CASES,
                graphs={label: info for label, _, _, info in fixtures()},
                predicted_admission={"packed": 512, "floor32": 32},
                layouts=LAYOUTS, order=ORDER)


if __name__ == "__main__":
    print(as_json(registration()))
