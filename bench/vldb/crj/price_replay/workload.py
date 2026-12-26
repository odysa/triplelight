"""Reconstruct all graph bytes, ordered ticket bags and query streams from small rules."""

from collections import Counter, defaultdict

if __package__:
    from . import oracle
else:
    import oracle


# (positive roots, distractors before the direct hit, opposite distractors)
HUBS = {
    "tie": (3, 0, 16),
    "long": (4, 10, 51),
    "threshold": (4, 10, 19),
    "heavy": (9, 30, 320),
    "gap": (9, 30, 49),
}
BASE = (*HUBS, "apart-hubs", "late", "early", "end")
EXTRA = ("decoy", "delayed", "free-skip", "direct", "stutter", "stop")
CASES = {
    "price-panel-1": BASE,
    "price-cap-1": (*BASE, "scc"),
    "price-online-1": (*BASE, "scc", *EXTRA),
}
LIMITS = dict(
    cache_mib=1024, memory_mib=256, timeout_s=60, max_rows=1_000_000, max_bytes=32 << 20, rayon=2
)
BUILD = ["--build-external", "--parallel-load=1", "--build-memory-mb=256"]


def arcs(group):
    if group in HUBS:
        count, degree, distractors = HUBS[group]
        yield from ((x, 500) for x in range(1, count + 1))
        yield from ((500, 600 + j) for j in range(degree))
        yield 500, 900
        yield from ((100 + j, 900) for j in range(distractors))
    elif group == "apart-hubs":
        for x in range(1, 5):
            yield x, 500 + x
            yield from ((500 + x, 600 + 10 * x + j) for j in range(10))
            yield 500 + x, 900
        yield from ((100 + j, 900) for j in range(110))
    elif group == "late":
        yield from ((5, j) for j in range(30, 40))
        yield 6, 5
        for x in range(1, 5):
            yield from ((x, 5), (x, 500 + x), (500 + x, 700 + x), (700 + x, 900))
        yield from ((100 + j, 900) for j in range(220))
    elif group == "end":
        yield from ((x, x + 1) for x in range(1, 20))
        yield 23, 900
    elif group == "scc":
        yield from ((1, 1), (1, 2), (1, 60), (2, 1), (60, 100))
        yield from ((x, 100) for x in range(10, 20))
    elif group == "zz_empty":
        yield 51, 50
    elif group == "zz_direct":
        yield from ((1, 20), (2, 20))
        yield from ((20, x) for x in (30, 31, 100, 150))
        yield from ((x, 100) for x in range(3, 16))
    elif group == "zz_stutter":
        yield from ((1, 5), (1, 50), (2, 5), (2, 80))
        yield from ((5, x) for x in (30, 31, 32, 33))
        yield from ((x, 100) for x in (*range(10, 14), *range(50, 71), 80))
    elif group == "zz_stop":
        yield 1, 20
        yield from ((20, x) for x in (30, 31, 32, 33))
        yield from ((3, 100), (4, 100))
    else:
        raise ValueError(group)


def iri(group, x):
    return f"urn:mh:{group}_{x:04d}"


def graph_bytes(panel):
    groups = [x for x in BASE if x != "early"]
    if panel != "price-panel-1":
        groups.append("scc")
    if panel == "price-online-1":
        groups.extend(("zz_empty", "zz_direct", "zz_stop", "zz_stutter"))
    triples = [
        f"<{iri(group, x)}> <urn:mh:shared> <{iri(group, y)}> .\n"
        for group in groups
        for x, y in arcs(group)
    ]
    triples.append("<urn:mh:unused-from> <urn:mh:apart> <urn:mh:unused-to> .\n")
    return "".join(triples).encode("ascii")


def tickets(case):
    if case in ("delayed", "decoy"):
        rows = tickets("scc")[:2]
        if case == "decoy":
            return [*rows, (iri("scc", 10), iri("scc", 100), "urn:mh:t10"), rows[1]]
        return [*rows, (iri("zz_empty", 50), iri("scc", 100), "urn:mh:t50")]
    group = {"early": "late", "mixed": "long", "free-skip": "late"}.get(case, case)
    if case in ("direct", "stutter", "stop"):
        group = "zz_" + case
    default = range(1, HUBS.get(group, (4,))[0] + 1)
    roots = {
        "late": (1, 2, 3, 4, 5, 6),
        "early": (5, 6, 1, 2, 3, 4),
        "end": (1, 2, 23, 3),
        "scc": (1, 2),
        "free-skip": (5, 30, 1),
        "stop": (1,),
        "direct": (1, 2),
        "stutter": (1, 2),
    }.get(case, default)
    goal = iri(group, 100 if group == "scc" or group.startswith("zz_") else 900)
    rows = [(iri(group, x), goal, f"urn:mh:t{x}") for x in roots]
    if case not in EXTRA:
        chosen = rows[roots.index(23 if case == "end" else 1)]
        rows.extend((chosen, (chosen[0], goal, "urn:mh:more")))
        if group == "late":
            rows.append(rows[roots.index(5)])
        if case == "mixed":
            rows.append((iri(group, 1), iri(group, 500), "urn:mh:other-goal"))
    return rows


def orient(rows, side):
    return [(y, x, w) if side == "reverse" else (x, y, w) for x, y, w in rows]


def query(case, side):
    rows = " ".join(f"(<{x}> <{y}> <{w}>)" for x, y, w in orient(tickets(case), side))
    atom = "(^<urn:mh:shared>)" if side == "reverse" else "<urn:mh:shared>"
    return f"SELECT ?s ?t ?w WHERE {{ VALUES (?s ?t ?w) {{ {rows} }} ?s {atom}+ ?t . }}\n".encode()


def answer(case, side):
    """Independent positive-length reachability on names, including the mixed goals."""
    groups = {x.rsplit("_", 1)[0].removeprefix("urn:mh:") for x, _, _ in tickets(case)}
    adj = defaultdict(list)
    for group in groups:
        for x, y in arcs(group):
            adj[iri(group, x)].append(iri(group, y))
    rows = []
    for x, y, w in tickets(case):
        seen = set()
        frontier = [x]
        while frontier:
            node = frontier.pop()
            for v in adj[node]:
                if v not in seen:
                    seen.add(v)
                    frontier.append(v)
        if y in seen:
            rows.append((x, y, w))
    return Counter(orient(rows, side))


def signature(bag):
    return dict(rows=sum(bag.values()), typed=oracle.digest(oracle.encode(sorted(bag.items()))))


def schedule(panel, version):
    cases = CASES[panel]
    policies = oracle.POLICY[version]
    if panel != "price-panel-1":
        policies = policies[-1:]
    for side in ("forward", "reverse"):

        def job(policy, label, phase, queries):
            strategy = None if policy == "original" else policy + "-" + side
            name = "off-" + side if strategy is None else strategy + "-" + label
            return dict(
                name=name,
                strategy=strategy,
                side=side,
                queries=list(queries),
                phase=phase,
                policy=policy,
                wave=0,
                memory=0 if phase == "memory_limit" else 256,
                timeout=0 if phase == "timeout" else 60,
                query_sha256=oracle.digest(b"".join(query(k, side) for k in queries)),
            )

        yield job("original", "off", "diag", (*cases, "mixed"))
        for policy in policies:
            for case in cases:
                yield job(policy, case, "tiny", (case,))
            yield job(policy, "meter", "diag", cases)
            yield job(policy, "mixed", "diag", ("mixed",))
            yield job(policy, "refuse", "memory_limit", ("long",))
            yield job(policy, "expire", "timeout", ("long",))
