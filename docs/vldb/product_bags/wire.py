"""Decode full typed HDT transcripts after exact global blank-node relabeling."""

from ..anchors import terms
from ..cardinality import java, volume_io
from . import blanks
from .partition import require

ROWS = 100_000
WIRE = 33_554_432
REFUSED = volume_io.REVISIT | {"rows", "bytes", "window", "terms", "frontier"}


def rows(lines, names, count):
    used = 0
    for _ in range(count):
        line = next(lines)
        used += len(line) + 1
        # The Java writer checks the bound before its final newline.
        require(used <= WIRE + 1, "over-limit wire")
        entry, *tokens = line.split(" ")
        require(entry == "R" and len(tokens) == len(names), "wrong row shape")
        yield dict(zip(names, map(terms.term, tokens), strict=True))


def decode(raw, layout):
    lines = iter(raw.decode("ascii").splitlines())
    require(raw.endswith(b"\n") and b"\r" not in raw, "incomplete transcript")
    header, *values = next(lines).split()
    fields = ("triples", "subjects", "predicates", "objects", "shared")
    graph = dict(zip(fields, map(java.numeric, values), strict=True))
    require(
        header == "H"
        and 0 <= graph["shared"] <= min(graph["subjects"], graph["objects"])
        and all(0 < graph[k] <= graph["triples"] for k in fields[1:-1]),
        "wrong graph metadata",
    )
    results = []
    for i, names in enumerate(layout):
        tag, index, status, number, *metrics = next(lines).split()
        require(
            tag == "A" and index == str(i) and 0 < len(names) == len(set(names)) <= 16, "assignment drift"
        )
        work = volume_io.performance(metrics, status)
        if status != "complete":
            require(status in REFUSED and number == "-", "invalid refusal or partial answer")
            results.append(dict(status=status, work=work))
            continue
        count = java.numeric(number)
        require(count <= ROWS, "over-limit answer")
        answer = blanks.normalize(names, rows(lines, names, count))
        results.append(dict(answer, work=work))
    require(next(lines) == f"E {len(layout)}" and next(lines, None) is None, "invalid terminator")
    return graph, results
