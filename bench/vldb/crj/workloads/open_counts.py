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
DIRECTIONS = ("forward", "reverse")


def steps(family, n):
    """Logical arcs in the direction of the path, before physical reversal."""
    if family == "disjoint":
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
    elif family in ("chain", "cycle"):
        for i in range(n - 1):
            yield f"k{i}", f"k{i + 1}"
        if family == "cycle":
            yield f"k{n - 1}", "k0"
    else:
        raise ValueError("unknown family")


def tails(family, n, fanout):
    # Distinct middle witnesses can share y0. The separate z has only
    # the reflexive witness, even when every step vertex lies on a cycle.
    yield "z", "y0"
    if family in ("overlap", "split"):
        yield "k1", "y0"
    start = n - 1 if family == "chain" else 0
    end = n if family in ("cycle", "disjoint") else start + 1
    for i in range(start, end):
        for y in range(fanout):
            yield f"k{i}", f"y{y}"


def expected(family, n, fanout):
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
    step = f"(^{p})" if direction == "reverse" else p
    request = f"SELECT (COUNT(*) AS ?count) WHERE {{ ?s {step}*/{q} ?y }}".encode()
    truth = expected(family, n, fanout)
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
    if min(sizes) < 2 or fanout < 1 or not set(families) <= set(FAMILIES) or not set(directions) <= set(DIRECTIONS):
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
            for pred, relation in ((p, steps(family, n)), (q, tails(family, n, fanout))):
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
    parser.add_argument("--families", choices=FAMILIES, nargs="+", default=list(FAMILIES))
    parser.add_argument("--directions", choices=DIRECTIONS, nargs="+", default=list(DIRECTIONS))
    args = parser.parse_args()
    suite = generate(args.output, args.sizes, args.fanout, args.families, args.directions)
    print(len(suite["cases"]), suite["triples"], suite["graph_sha256"])
