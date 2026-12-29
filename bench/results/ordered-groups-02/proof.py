"""Independent graph and JSON replay, restricted to the exact generated all-IRI panel."""

from collections import defaultdict, deque
from hashlib import sha256
from itertools import pairwise

from receipts import ACTIONS, parse, require

PREFIX = b'{"head":{"vars":["action","event","x","y"]},"results":{"bindings":['
BINDING = (
    b'{"action":{"type":"uri","value":"%s"},"event":{"type":"uri","value":"%s"},'
    b'"x":{"type":"uri","value":"%s"},"y":{"type":"uri","value":"%s"}}'
)


def read_graph(path):
    # No generic RDF parser is needed. The caller verifies the entire source digest first.
    edges = defaultdict(lambda: defaultdict(list))
    n = 0
    with path.open("rb") as fp:
        for line in fp:
            s, p, o, _ = line.split()
            edges[p[1:-1]][s[1:-1]].append(o[1:-1])
            n += 1
    require(n == 258028, "triple count")
    for j in range(24):
        a = edges[relation(j)]
        b = edges[relation(j + 24)]
        require({(u, v) for u in a for v in a[u]} == {(u, v) for v in b for u in b[v]}, "transpose")
    return edges


def relation(j):
    return f"urn:tl:predicate:{3085 + j}".encode("ascii")


def propagate(reverse, targets):
    """One bit per supplier. A bit enters the answer only on arrival via an edge."""
    arrivals = defaultdict(int)
    pending = deque((v, 1 << i) for i, v in enumerate(targets))
    while pending:
        u, mask = pending.popleft()
        for v in reverse.get(u, ()):
            new = mask & ~arrivals[v]
            if new:
                arrivals[v] |= new
                pending.append((v, new))
    return arrivals


def ordered(edges, i):
    ((action, (g,)),) = edges[f"urn:tl:select:{i:04d}".encode("ascii")].items()
    (group,) = edges[b"urn:tl:locals"][g]
    roots = sorted(edges[b"urn:tl:local"][group])
    events = sorted(edges[b"urn:tl:member"][g])
    suppliers = {}
    for event in events:
        (y,) = edges[b"urn:tl:supplier"][event]
        suppliers[event] = y
    targets = sorted(set(suppliers.values()))
    # Each project uses six snapshots. Dropped edges use the old snapshot, additions the new one.
    j = i // 10 * 6 + i % 10 // 2 + i % 2
    masks = propagate(edges[relation(j + 24)], targets)
    matches = {y: [x for x in roots if masks[x] & (1 << p)] for p, y in enumerate(targets)}
    active_x = {x for x in roots if masks[x]}
    active_y = {y for y in targets if matches[y]}
    positive = [y for y in suppliers.values() if y in active_y]
    active_events = len(positive)
    # Least-significant key first. After sorting y, crossing x ranges
    # force an x scatter. After sorting (x,y), event inversions force another.
    force_x = any(matches[y][-1] > matches[z][0] for y, z in pairwise(sorted(active_y)))
    force_event = any((matches[y][-1], y) > (matches[z][0], z) for y, z in pairwise(positive))
    min_passes = int(force_x) + int(force_event)
    geometry = {
        "slots": len(roots) * len(events),
        "pairs": len(roots) * len(targets),
        "cells": sum(map(len, matches.values())),
        "distinct": 1 + active_events + len(active_x | active_y),
        "x_keys": len(roots),
        "y_keys": len(targets),
        "varying": sum(m > 1 for m in (len(active_x), len(active_y), active_events)),
        "inner": len(active_x),
        "encoded": len(active_x) + active_events,
    }
    rows = ((action, event, x, y) for event, y in suppliers.items() for x in matches[y])
    return geometry, min_passes, rows


def hashes(rows):
    terms = sha256()
    wire = sha256(PREFIX)
    size = len(PREFIX)
    count = 0
    last = ()
    for row in rows:
        require(row > last, "expected unique, sorted answer")
        terms.update(b"\t".join(row) + b"\n")
        chunk = (b"," if count else b"") + BINDING % row
        wire.update(chunk)
        size += len(chunk)
        last = row
        count += 1
    wire.update(b"]}}")
    return str(count), terms.hexdigest(), str(size + 3), wire.hexdigest()


def verify(source, answers, diagnostics):
    edges = read_graph(source / "inputs" / "work.nt")
    header = "action slots pairs cells rows edge_visits distinct varying passes encoded inner x_keys y_keys"
    refs = parse(answers, "action rows sha256 body_bytes body_sha256")
    work = parse(diagnostics, header)
    for i, (action, ref, counts) in enumerate(zip(ACTIONS, refs, work, strict=True)):
        geometry, min_passes, rows = ordered(edges, i)
        record = dict(zip(header.split(), counts, strict=True))
        require(
            action == record["action"] == ref[0]
            and all(str(n) == record[k] for k, n in geometry.items()),
            "source and producer geometry disagree",
        )
        require(min_passes <= int(record["passes"]), "impossible scatter count")
        require(hashes(rows) == tuple(ref[1:]), "ordered graph terms or complete JSON differ")
