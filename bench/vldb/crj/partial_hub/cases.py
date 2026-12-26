"""Synthetic single-goal batches, an independent transpose oracle and fixed real controls."""
from collections import defaultdict
from dataclasses import dataclass
import json

from ...run_queries import canonical
from ...wdbench.prepare import cases, digest
from ..workloads.families import Batch, EDGE, Graph, node


@dataclass(frozen=True)
class Case:
    key: str
    query: bytes
    variables: set
    expected: list
    direction: str
    control: str
    # An identity verdict needs subject/object incidence, even for a known predicate.
    goal_active: bool | None = None


def require(ok, why):
    if not ok:
        raise ValueError(why)


def batches(g, n, h):
    """In every ordinary batch, the first negative leaves a genuinely closed hub."""
    hub, goal, tip = g.fresh(3)
    roots = g.fresh(n)
    leaves = g.fresh(h)
    g.edges.update((hub, leaf) for leaf in leaves)
    # Keep a shared reverse search alive during later paired probes.
    g.edges.update((v, goal) for v in g.fresh(n * (2*h+10)))
    branches = []
    for s in roots:
        branch = g.fresh(3)
        branches.append(branch)
        g.path([s, *branch])
        g.edges.add((s, hub))
    seeds = [(s, goal) for s in roots]
    yield "gates", seeds
    # A copy without the private branches is already coverable by a whole-frontier seal.
    bare = g.fresh(n)
    g.edges.update((s, hub) for s in bare)
    yield "entire", [seeds[0], *((s, goal) for s in bare)]
    # One shared skip must leave all other branches live. Different paths to
    # the same target do not multiply a path answer, duplicate bindings do.
    pivot, good = g.fresh(2)
    g.edges.add((pivot, hub))
    for _ in range(4):
        g.path([pivot, *g.fresh(3), goal])
    g.path([good, *g.fresh(3), goal])
    yield "pending", [seeds[0], (pivot, goal), (good, goal), seeds[-1]]
    fresh, = g.fresh(1)
    g.path([fresh, hub])
    g.path([fresh, *g.fresh(2), goal])
    yield "interleaved", [(good, goal), (pivot, goal), seeds[0], (fresh, goal), (good, goal), seeds[1]]
    yield "duplicates", [seeds[0], (pivot, goal), seeds[-1], (good, goal)] * 4
    # One vertex differs, with an exit from the near-copy leading to the goal.
    near, source = g.fresh(2)
    g.edges.update((near, leaf) for leaf in leaves[:-1])
    g.path([near, tip, goal])
    g.path([source, near])
    yield "almost", [seeds[0], (source, goal), seeds[1]]
    # Same root revisited for a goal inside the previously excluded closure.
    yield "divergent", [seeds[0], seeds[1], (roots[1], leaves[0]), (roots[0], branches[0][-1])]
    yield "positive", [(s, leaves[0]) for s in roots]
    loop, dead, live = g.fresh(3)
    g.path([loop, dead, loop])
    g.path([live, loop])
    g.path([live, *g.fresh(2), goal])
    yield "cycle", [(loop, goal), (live, goal), (dead, goal)]
    yield "return", [(loop, loop), (dead, loop), (live, loop)]
    yield "diagonal", [seeds[0], (goal, goal), (pivot, goal)]
    yield "reflexive", [seeds[0], (goal, goal), (pivot, goal)]
    yield "constant", seeds + [(pivot, goal)] * 2


def expected(batch, edges, columns, active):
    """Backward graph search from each distinct target. Seed only actual incoming edges for +."""
    previous = defaultdict(set)
    for x, y in edges:
        s, t = (y, x) if batch.inverse else (x, y)
        previous[t].add(s)
    sources = {}
    for target in {t for _, t in batch.pairs}:
        stack = list(previous[target])
        reached = set()
        while stack:
            x = stack.pop()
            if x not in reached:
                reached.add(x)
                stack.extend(previous[x] - reached)
        if not batch.plus and target in active:
            reached.add(target)
        sources[target] = reached
    rows = []
    for i, (s, t) in enumerate(batch.pairs):
        if s in sources[t]:
            mapping = batch.binding(i, s, t)
            rows.append({v: dict(type="uri", value=mapping[v]) for v in columns})
    document = dict(head=dict(vars=columns), results=dict(bindings=rows))
    return canonical(json.dumps(document).encode(), False)


def make(batch, edges):
    cols = list(batch.variables)
    query = batch.query()
    if batch.family == "constant":
        fixed = "s" if batch.inverse else "t"
        index = 0 if batch.inverse else 1
        cols.remove(fixed)
        names = " ".join("?" + c for c in cols)
        values = []
        for i, (s, t) in enumerate(batch.pairs):
            row = batch.binding(i, s, t)
            values.append("(" + " ".join(f"<{row[c]}>" for c in cols) + ")")
        term = f"<{node(batch.pairs[0][index])}>"
        path = f"{term} (^<{EDGE}>)+ ?t" if batch.inverse else f"?s <{EDGE}>+ {term}"
        query = f"SELECT {names} WHERE {{ VALUES ({names}) {{ {' '.join(values)} }} {path} }}".encode()
    side = "reverse" if batch.inverse else "forward"
    # In these single-predicate fixtures, edge endpoints are the entire active
    # domain. A predicate-only IRI is not in it. Do not infer this from a tape.
    active = {v for edge in edges for v in edge} if not batch.plus else set()
    goals = {s if batch.inverse else t for s, t in batch.pairs}
    identity = goals <= active if not batch.plus and len(goals) == 1 else None
    return Case(batch.family + "-" + side, query, set(cols), expected(batch, edges, cols, active),
                side, batch.family, identity)


def synthetic(n=8, h=16):
    require(2 <= n <= 512 and 2 <= h <= 8192 and n*h <= 1_000_000, "invalid synthetic scale")
    g = Graph()
    families = list(batches(g, n, h))
    result = []
    for name, demands in families:
        for reverse in (False, True):
            pairs = [(t, s) for s, t in demands] if reverse else demands
            b = Batch(name, n, pairs, plus=name != "reflexive", inverse=reverse)
            result.append(make(b, g.edges))
    # One repeated RDF triple has set semantics, unlike the duplicated VALUES rows.
    def triple(edge):
        a, b = edge
        return f"<{node(a)}> <{EDGE}> <{node(b)}> .\n".encode()
    arcs = sorted(g.edges)
    repeated = next(e for e in arcs if e[0] == 1)
    graph = b"".join(map(triple, arcs)) + triple(repeated)
    return graph, len(g.edges), result


def real(source, store):
    """The ten bound-pair WDBench cases and three historical unary controls. Never copy text."""
    from ..bound_selection import CONTROLS, HISTORY, oracle
    from ..prefixes.capture import MANIFEST, REFERENCE, reference
    require(digest((store / "MANIFEST").read_bytes()) == MANIFEST, "wrong mapped graph")
    require(digest(REFERENCE.read_bytes()) == "8137214ea35e989659e3e8205b624ed244a4c79a59ebe356b948a3cf1a8b81da",
            "changed HDT panel")
    answers, meta = oracle()
    require(meta["jena_reference"] == "e98c84dc0dfa205dad4458d822d9e193e789a92fe3aace4593fce7dd00420aee"
            and digest((HISTORY / "sweep7-ids.json").read_bytes()) ==
            "e94e18de5e54574ff9538835a9b4904e7aa6aef91023b6009576c5caa356967c", "changed Jena controls")
    ref = reference()
    hashes = meta["queries"] | ref["query_sha256"]
    answers.update(ref["answers"])
    chosen = [c for c in cases(source, "full") if c.key in hashes]
    require(len(chosen) == 13 and {c.key: digest(c.query) for c in chosen} == hashes,
            "different WDBench schedule")
    return ref["expected_triples"], [Case(c.key, c.query, c.variables, answers[c.key], "both",
        "unary" if c.key in CONTROLS else "historical-crj") for c in chosen]
