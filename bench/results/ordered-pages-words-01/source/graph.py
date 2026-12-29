"""Graph replay using the independent reverse traversal published with the whole answers."""

import sys
from bisect import bisect_left
from collections import Counter

import pages
from pages import require


def stress(rows):
    """Evaluate every legal start via range updates over sorted binary prefixes."""
    events = sorted({r[1] for r in rows})
    terms = sorted({term for r in rows for term in r[2:]})
    ranks = {term: i for i, term in enumerate([rows[0][0], *events, *terms])}
    require(len(ranks) <= 65536, "rank lane overflow")
    keys = [ranks[e] << 32 | ranks[x] << 16 | ranks[y] for _, e, x, y in rows]
    cells = [key & 0xFFFFFFFF for key in keys]
    m = len(rows) - 31
    changes = [0] * (m + 1)
    pending = [(0, len(rows))]
    while pending:
        lo, hi = pending.pop()
        if hi - lo < 2:
            continue
        # The interval contributes to exactly the 32-row pages it intersects.
        weight = 2 * len(set(cells[lo:hi]))
        changes[max(0, lo - 31)] += weight
        changes[min(m, hi)] -= weight
        shift = (keys[lo] ^ keys[hi - 1]).bit_length() - 1
        split = bisect_left(keys, keys[hi - 1] >> shift << shift, lo, hi)
        require(lo < split < hi, "degenerate order prefix")
        pending.extend(((lo, split), (split, hi)))
    total = 32
    best = (-1, -1)
    for start in range(m):
        total += changes[start]
        if total > best[0]:
            best = (total, start)
    require(total + changes[-1] == 32, "unclosed score intervals")
    return best


def verify(path, results, panels):
    require(pages.file_hash(path) == pages.GRAPH, "graph digest")
    _, refs, diagnostics = pages.whole(results)
    # The public proof module checks graph size and all 24 transpose relationships.
    sys.path.insert(0, str(results / "ordered-groups-01"))
    import proof

    edges = proof.read_graph(path)
    tested = 0
    for i, ref in enumerate(refs):
        shape, _, ordered = proof.ordered(edges, i)
        rows = list(ordered)
        expected = tuple(
            ref[key] for key in ("rows", "sha256", "body_bytes", "body_sha256")
        )
        require(proof.hashes(rows) == expected, "whole answer")
        require(
            all(int(diagnostics[i][k]) == v for k, v in shape.items()), "whole geometry"
        )
        pressure = stress(rows)
        lengths = Counter(row[1] for row in rows)
        for requests in panels.values():
            for base in range(i * 4, len(requests), 160):
                q = requests[base]
                page = rows[q.offset : q.offset + 32]
                if q.panel == "stress":
                    require(
                        (q.max_scans, q.offset) == pressure,
                        "first maximum stress location",
                    )
                mapped = 0
                if shape["x_keys"] < shape["y_keys"]:
                    mapped = sum(lengths[event] for event in {r[1] for r in page})
                require(q.mapped == mapped, "predicted remap count")
                body = (
                    proof.PREFIX
                    + b",".join(proof.BINDING % row for row in page)
                    + b"]}}"
                )
                for req in requests[base : base + 4]:
                    pages.check_body(body, req)
                    tested += 1
    require(tested == 640, "page coverage")
    return tested
