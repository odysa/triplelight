#!/usr/bin/env python3
"""Open-star count ablations with exact bags, overlap and traversal work."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from run_queries import canonical
finally:
    sys.path.pop(0)

FAMILIES = ("disjoint", "leaf", "domain", "overlap", "split", "chain", "cycle")
EXTRA_EDGES = {"cycle-noise": (("a", "u"),), "cycle-miss": (("a", "u"),),
               "cycle-gap": (("a", "u"), ("b", "v")), "cycle-fan": (("a", "u"), ("b", "u"))}
ORBIT_FAMILIES = ("weighted-chain", *EXTRA_EDGES, "lasso", "late-fork", "oneway")
PROJECTION_FAMILIES = ("spaced", "rare", "broadcast", "repeat", "spray")
ALL_FAMILIES = FAMILIES + ORBIT_FAMILIES + PROJECTION_FAMILIES
DIRECTIONS = ("forward", "reverse")


def steps(family, n):
    """Logical arcs in the direction of the path, before physical reversal."""
    if family == "spray":
        yield "a", "x"
        for j in range(n):
            yield "x", f"h{j}"
    elif family in PROJECTION_FAMILIES:
        # Interleave candidate step targets and ordinary leaves in lexical
        # order. Each h sees n leaves or n continuing predecessors.
        for i in range(n):
            x, hub = f"x{i:05d}", f"h{i}"
            yield f"a{i}", x
            if family != "broadcast":
                yield x, hub
            if family == "repeat":
                yield hub, f"t{i}"
            for j in range(n):
                source = f"x{j:05d}" if family == "broadcast" else f"x{j:05d}l{i}"
                yield source, hub
    elif family == "disjoint":
        for i in range(n):
            yield f"s{i}", f"d{i}"
    elif family in ("leaf", "domain"):
        yield "k0", "k0"
        for i in range(n):
            yield f"s{i}", "k0"
            if family == "domain":
                yield f"a{i}", f"d{i}"
    elif family in ("overlap", "split"):
        yield "k1", "k0"
        yield "k0", "k1"
        for i in range(n):
            yield f"s{i}", "k0"
            yield f"s{i}" if family == "overlap" else f"a{i}", "k1"
    elif family == "oneway":
        yield "k0", "k1"
        for i in range(n):
            yield f"s{i}", "k0"
            yield f"a{i}", "k1"
    elif family in ("lasso", "late-fork"):
        for i in range(n - 1):
            yield f"k{i+1}", f"k{i}"
        if family == "lasso":
            yield f"k{n//2}", f"k{n-1}"
        else:
            yield "leaf", f"k{n-2}"
    elif family in ("chain", "cycle", "weighted-chain", *EXTRA_EDGES):
        for i in range(n - 1):
            yield f"k{i}", f"k{i + 1}"
        if family in ("cycle", *EXTRA_EDGES):
            yield f"k{n - 1}", "k0"
        yield from EXTRA_EDGES.get(family, ())
    else:
        raise ValueError("unknown family")


def tails(family, n, fanout):
    # Distinct middle witnesses can share y0. The separate z has only
    # the reflexive witness, even when every step vertex lies on a cycle.
    if family == "repeat":
        raise ValueError("suffix is the step itself")
    yield "z", "y0"
    if family in PROJECTION_FAMILIES:
        for i in range(1 if family in ("rare", "spray") else n):
            for j in range(fanout):
                yield f"h{i}", f"y{j}"
        return
    if family in ("weighted-chain", "lasso", *EXTRA_EDGES):
        for i in range(n):
            for y in range(1 + i % fanout):
                yield f"k{i}", f"y{y}"
        if family in ("cycle-miss", "cycle-gap", "cycle-fan"):
            yield "u", "y0"
        if family == "cycle-gap":
            yield "v", "y0"
        if family == "cycle-fan":
            yield "u", "y1"
        return
    if family in ("overlap", "split", "oneway"):
        yield "k1", "y0"
    start = n - 1 if family == "chain" else 0
    end = n if family in ("cycle", "disjoint") else start + 1
    for i in range(start, end):
        for y in range(fanout):
            yield f"k{i}", f"y{y}"


def orbit_expected(family, n, fanout):
    """The family formulas give independent per-key reach and posting sizes."""
    # Each tuple is (suffix fanout, distinct starts, active postings, largest
    # posting, immediate non-loop predecessors). Include the isolated z.
    rows = [(1, 1, 0, 0, 0)]
    if family == "oneway":
        step, keys = 2 * n + 1, 2
        rows.extend([(fanout, n + 1, 1, n, n), (1, 2 * n + 2, 2, n + 1, n + 1)])
    elif family == "late-fork":
        step, keys = n, n - 1
        rows.append((fanout, n + 1, n - 1, 2, 1 + int(n == 2)))
    else:
        step = n - (family == "weighted-chain") + len(EXTRA_EDGES.get(family, ()))
        keys = step - (family == "cycle-fan")
        for i in range(n):
            fan = 1 + i % fanout
            if family == "weighted-chain":
                rows.append((fan, i + 1, i, int(i != 0), int(i != 0)))
            elif family == "lasso":
                size = n - min(i, n // 2)
                rows.append((fan, size, size, 1, int(size != 1)))
            else:
                rows.append((fan, n, n, 1, 1))
        if family in ("cycle-miss", "cycle-gap"):
            rows.extend([(1, 2, 1, 1, 1)] * (1 + (family == "cycle-gap")))
        if family == "cycle-fan":
            rows.append((2, 3, 1, 2, 2))
    overlap = [entry for entry in rows if entry[2]]
    active = sum(x[2] for x in overlap)
    pivot = sum(x[3] for x in overlap)
    # Oneway's second root scans postings of size n and n+1. In every
    # other family only the pivot can have multiple predecessors.
    residual = n if family == "oneway" else active - len(overlap)
    work = dict(visited=sum(x[1] for x in overlap), max_visited=max(x[1] for x in overlap),
                active_rows=active, max_active=max(x[2] for x in overlap), pivot_values=pivot,
                residual_values=residual, lower_rows=sum(x[0] * (1 + x[4]) for x in rows),
                witnesses=sum(x[1] for x in rows))
    return dict(step=step, step_keys=keys, suffix=sum(x[0] for x in rows), overlap=len(overlap),
                rows=sum(x[0] * x[1] for x in rows), work=work)


def projection_expected(family, n, fanout, direction):
    if family == "repeat":
        edges = n * (n + 3)
        if direction == "reverse":
            # Targets of the logical step are sources of the stored suffix.
            # x, h and t have suffix degrees 1, n+1, 1 and reach sizes 2, n+3, n+4.
            overlap = 3*n
            total = n * (2 + (n + 1) * (n + 3) + n + 4)
            work = dict(visited=n*(2*n+9), max_visited=n+4, active_rows=6*n, max_active=3,
                        pivot_values=n*(2*n+3), residual_values=3*n,
                        lower_rows=n*((n+1)*(n+2)+4), witnesses=n*(2*n+9))
        else:
            overlap = 2*n
            total = n * (2*n+6)
            work = dict(visited=n*(n+5), max_visited=n+3, active_rows=3*n, max_active=2,
                        pivot_values=n*(n+2), residual_values=n, lower_rows=n*(2*n+5), witnesses=total)
        return dict(step=edges, step_keys=3*n, suffix=edges, overlap=overlap, rows=total,
                    work=work, projection=dict(keys=2*n, edges=2*n))
    roots = 1 if family in ("rare", "spray") else n
    if family == "spray":
        edges, keys, reached, active, pivot = n+1, n+1, 3, 2, 1
        projection = dict(keys=1, edges=n)
    elif family == "broadcast":
        edges, keys, reached, active, pivot = n*(n+1), 2*n, 2*n+1, n+1, n
        projection = dict(keys=n, edges=n*n)
    else:
        edges, keys, reached, active, pivot = n*(n+2), 2*n, n+3, 2, n+1
        projection = dict(keys=n, edges=n)
    work = dict(visited=roots*reached, max_visited=reached, active_rows=roots*active,
                max_active=active, pivot_values=roots*pivot, residual_values=roots*(active-1),
                lower_rows=1+roots*fanout*(1+pivot), witnesses=1+roots*reached)
    return dict(step=edges, step_keys=keys, suffix=1+roots*fanout, overlap=roots,
                rows=1+roots*reached*fanout, work=work, projection=projection)


def expected(family, n, fanout, direction="forward"):
    if family in PROJECTION_FAMILIES:
        return projection_expected(family, n, fanout, direction)
    if family in ORBIT_FAMILIES:
        return orbit_expected(family, n, fanout)
    # Each family has uniform reach size across all overlapping roots.
    # links is total suffix fanout on those roots. The one-step bound
    # excludes direct loops. Include the lone isolated suffix at z.
    isolated = 1
    if family == "disjoint":
        step, keys = n, n
        isolated += n * fanout
        roots = links = reached = active = direct = pivot = residual = 0
    elif family in ("leaf", "domain"):
        extra = n if family == "domain" else 0
        step, keys = n + 1 + extra, 1 + extra
        roots, links = 1, fanout
        reached, active, direct = n + 1, 1, n
        pivot, residual = n + 1, 0
    elif family in ("overlap", "split"):
        step, keys = 2 * n + 2, 2
        roots, links = 2, fanout + 1
        reached, active, direct = (n if family == "overlap" else 2 * n) + 2, 2, n + 1
        pivot = residual = n + 1
    elif family in ("chain", "cycle"):
        roots = 1 if family == "chain" else n
        links = roots * fanout
        reached, active, direct = n, n - int(family == "chain"), 1
        step = keys = active
        pivot, residual = 1, active - 1
    else:
        raise ValueError("unknown family")
    work = dict(visited=roots * reached, max_visited=reached,
                active_rows=roots * active, max_active=active, pivot_values=roots * pivot,
                residual_values=roots * residual, lower_rows=isolated + links * (1 + direct),
                witnesses=1 + (n if family == "disjoint" else roots * reached))
    return dict(step=step, step_keys=keys, suffix=isolated + links, overlap=roots, rows=isolated + links * reached, work=work)


def query(family, n, fanout, direction):
    name = f"{family}-{n}-{direction}"
    p, q = f"<urn:step:{name}>", f"<urn:suffix:{name}>"
    if family == "repeat":
        q = p
    step = f"(^{p})" if direction == "reverse" else p
    request = f"SELECT (COUNT(*) AS ?count) WHERE {{ ?s {step}*/{q} ?y }}".encode()
    truth = expected(family, n, fanout, direction)
    if truth["rows"] >= 1 << 64:
        raise ValueError("choose a count representable in u64")
    cell = dict(type="literal", value=str(truth["rows"]), datatype="http://www.w3.org/2001/XMLSchema#integer")
    body = json.dumps(dict(head=dict(vars=["count"]), results=dict(bindings=[dict(count=cell)])))
    typed = canonical(body, False)
    case = dict(id=name, n=n, family=family, direction=direction, variables=["count"],
                expected_count=truth["rows"], typed=typed, ordered=typed, expected=truth,
                query_sha256=hashlib.sha256(request).hexdigest())
    return p, q, request, case


def generate(folder, sizes, fanout=3, families=FAMILIES, directions=DIRECTIONS):
    if any(not values or len(set(values)) != len(values) for values in (sizes, families, directions)):
        raise ValueError("nonempty lists of unique values required")
    if min(sizes) < 2 or fanout < 1 or not set(families) <= set(ALL_FAMILIES) or not set(directions) <= set(DIRECTIONS):
        raise ValueError("sizes >= 2, fanout >= 1 and known variants required")
    plans = [query(family, n, fanout, direction)
             for n in sizes for family in families for direction in directions]
    folder.mkdir()
    queries = folder / "queries"
    queries.mkdir()
    h = hashlib.sha256()
    total = 0
    with (folder / "graph.nt").open("xb") as output:
        for p, q, text, case in plans:
            (queries / (case["id"] + ".rq")).write_bytes(text)
            n, family = case["n"], case["family"]
            relations = [(p, steps(family, n))]
            if p != q:
                relations.append((q, tails(family, n, fanout)))
            for pred, relation in relations:
                for s, t in relation:
                    if pred == p and case["direction"] == "reverse":
                        s, t = t, s
                    line = f"<urn:vertex:{s}> {pred} <urn:vertex:{t}> .\n".encode()
                    output.write(line)
                    h.update(line)
                    total += 1
    meta = dict(format="crj-workloads-v1", split="open-counts", graph_sha256=h.hexdigest(),
                triples=total, sizes=list(sizes), fanout=fanout, cases=[plan[-1] for plan in plans])
    with (folder / "manifest.json").open("x") as out:
        print(json.dumps(meta, indent=2), file=out)
    return meta


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sizes", type=int, nargs="+", default=[16, 192])
    parser.add_argument("--fanout", type=int, default=3)
    parser.add_argument("--families", choices=ALL_FAMILIES, nargs="+", default=list(FAMILIES))
    parser.add_argument("--directions", choices=DIRECTIONS, nargs="+", default=list(DIRECTIONS))
    args = parser.parse_args()
    suite = generate(args.output, args.sizes, args.fanout, args.families, args.directions)
    print(len(suite["cases"]), suite["triples"], suite["graph_sha256"])
