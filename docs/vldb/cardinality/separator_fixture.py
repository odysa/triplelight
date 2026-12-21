"""Check separated and unsplit size recurrences against explicit mapping bags."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

from . import fixtures as f, java, separator
from .capture import canonical
from audit_pack import require
from prepare import digest


def examples():
    yield from f.examples()
    s, x, y, z = "?s", "?x", "?y", "?z"
    atoms = [(s, f.P, x), (x, f.P, y), (y, f.Q, z), (x, f.MISS, y), (y, f.P, x), (z, f.Q, s),
             (f.A, f.P, x), (s, f.Q, y), (z, f.P, z), (f.E, f.Q, f.D)]
    for a, b, c in product(atoms, repeat=3):
        yield [(s, f.P, f.C)], [[a], [b], [c]]
        yield [(s, f.P, f.C)], [[a, b], [c]]
        yield [(s, f.P, f.C), a], [[b], [c]]


def delayed_reuse(width):
    """Bind a shared subject, open independent optional names, reuse them much later."""
    first = [[("?s", f.P, f"?x{i}")] for i in range(width)]
    delayed = [[(f"?x{i}", f.P, f"?u{i}")] for i in range(width)]
    return [("?s", f.P, f.A)], first + delayed


def growth():
    root = [s for s, p, o in f.GRAPH if (p, o) == (f.P, f.A)]
    require(root == [f.A], "changed anchor")
    branches = [o for s, p, o in f.GRAPH if (s, p) == (root[0], f.P)]
    multiplicity = sum(max(1, sum((s, p) == (b, f.P) for s, p, _ in f.GRAPH)) for b in branches)
    require((len(branches), multiplicity) == (4, 8), "changed fan-out")
    for width in range(1, 8):
        form = delayed_reuse(width)
        if width <= 3:
            require(f.solve(f.GRAPH, *form) == multiplicity**width, "incorrect fixture product")
        yield f.query(*form), "count", multiplicity**width


def probes():
    for mandatory, arms in examples():
        count = f.solve(f.GRAPH, mandatory, arms)
        status = "predicate_join" if any(t[1].startswith("?") for t in mandatory) else "count"
        yield f.query(mandatory, arms), status, count
    # Repeated independent leaves require exact widening beyond unsigned 64-bit.
    yield f.query([(f.A, f.P, f"?r{i}") for i in range(32)], []), "count", 4**32
    # A failed disconnected member invalidates the whole right BGP, leaving
    # ?x unbound for the next arm. Splitting before the guard would be unsound.
    mandatory = [(f.E, f.P, f.X)]
    pair = [(f.A, f.P, "?x"), ("?y", f.MISS, "?z")]
    later = [("?x", f.Q, "?w")]
    for arms in ([pair], [pair, later], [pair[:1], pair[1:]], [pair[:1], pair[1:], later]):
        yield f.query(mandatory, arms), "count", f.solve(f.GRAPH, mandatory, arms)
    # A q continuation hides a change in bindings behind equal counts.
    # The same substitution with r instead changes the cardinality.
    unequal = [("?x", f.R, "?w")]
    for arms in ([pair, unequal], [pair[:1], pair[1:], unequal]):
        yield f.query(mandatory, arms), "count", f.solve(f.GRAPH, mandatory, arms)
    yield f.query([(f.A, f.P, f"?r{i}") for i in range(63)], []), "width", None
    for query, expected in (
        ("SELECT * { ?s <urn:test:p> ?x OPTIONAL { ?x <urn:test:q> ?y OPTIONAL { ?y <urn:test:r> ?z } } }",
         "algebra"),
        ("SELECT * { ?s <urn:test:p> ?x OPTIONAL { ?x <urn:test:q> ?y } ?y <urn:test:r> ?z }", "algebra"),
        ("SELECT * { ?s <urn:test:p> ?x FILTER(bound(?s)) }", "algebra"),
        ("SELECT * { _:x <urn:test:p> ?y }", "blank_pattern"),
        ("SELECT * { ?x <urn:test:p>+ ?y }", "path"),
        ("SELECT ?x { ?x <urn:test:p> ?y }", "projection"),
        ("SELECT * { ?s <urn:test:p> ?x OPTIONAL {} }", "empty_arm"),
    ):
        yield query.encode(), expected, None


def plan_pressure(command, folder, hdt):
    """Force the compiler bound before executing a potentially huge unsplit plan."""
    widths = (11, 30)
    data = b"".join(f.query(*delayed_reuse(k)) + b"\n" for k in widths)
    logs = {}
    for mode in ("fixture", "collide"):
        raw = java.execute(folder, "pressure-" + mode, [*command, hdt, str(len(f.GRAPH)), mode], data)
        rows = separator.unpack(raw, widths)
        for k, pair in rows.items():
            single, split = pair["single"], pair["split"]
            require(single["status"] == "plans" and single["activity"]["calls"] == 0
                    and single["activity"]["plans"] == separator.LIMITS["plans"], "missed compiler refusal")
            require(split["status"] == "count" and split["size"] == 8**k
                    and split["activity"]["plans"] == 7 * k + 1
                    and split["activity"]["visits"] <= 1 + 11 * k, "wrong separated plan")
        logs[mode] = dict(receipt_sha256=digest(raw), attempts=rows)
    return dict(input_sha256=digest(data), logs=logs)


def run(tool, folder):
    batch = list(probes())
    base = len(batch)
    batch.extend(growth())
    data = b"".join(q + b"\n" for q, _, _ in batch)
    keys = list(range(len(batch)))
    command = separator.compile_worker(tool, folder)
    graph = folder / "fixture.nt"
    graph.write_text("".join(" ".join(triple) + " .\n" for triple in f.GRAPH))
    hdt = folder / "fixture.hdt"
    java.execute(folder, "tiny", [*command[:-1], "TinyHdt", graph, hdt])
    syntax = java.execute(folder, "syntax", command, data)
    shapes = separator.unpack(syntax, keys, syntax=True)
    logs = {}
    for label in ("fixture", "collide"):
        raw = java.execute(folder, label, [*command, hdt, str(len(f.GRAPH)), label], data)
        records = separator.unpack(raw, keys)
        totals = {mode: Counter() for mode in separator.ARMS}
        statuses = Counter()
        for i, (_, expected, n) in enumerate(batch):
            parsed = "parsed" if expected == "count" else expected
            require(shapes[i][0] == parsed, f"different shape at {i}")
            statuses[expected] += 1
            for mode, entry in records[i].items():
                amount = n if expected == "count" else None
                require((entry["status"], entry["size"]) == (expected, amount), f"{label} {mode} difference at {i}")
                totals[mode].update(entry["activity"])
        scaling = {}
        for i in range(base, len(batch)):
            width = i - base + 1
            pair = {arm: entry["activity"] for arm, entry in records[i].items()}
            require(pair["split"]["visits"] <= 1 + 11 * width, "unexpected component work")
            require(pair["single"]["visits"] >= 4**width, "unexpected chronological work")
            require(pair["single"]["plans"] == 6 * 2**width - 4
                    and pair["split"]["plans"] == 7 * width + 1, "wrong delayed-reuse plan count")
            scaling[str(width)] = pair
        logs[label] = dict(statuses=statuses, measured=totals, scaling=scaling, raw_sha256=digest(raw))
    return dict(graph_sha256=digest(graph.read_bytes()), input_sha256=digest(data),
                expected_sha256=digest(canonical([[status, n] for _, status, n in batch])),
                syntax_sha256=digest(syntax), examples=len(keys), logs=logs,
                compiler_pressure=plan_pressure(command, folder, hdt))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path)
    parser.add_argument("private", type=Path)
    args = parser.parse_args()
    args.private.mkdir()
    print(json.dumps(run(args.tool, args.private), sort_keys=True, indent=2))
