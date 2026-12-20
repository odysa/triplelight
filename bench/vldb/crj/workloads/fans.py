"""Fixed fan-out fixtures with repeated, contained and fresh neighborhoods."""
import json

from families import EDGE, node

FAMILIES = ("singleton", "equal", "subset", "fresh", "wide", "reverse", "nullable")


def fixtures(g, n):
    for family in FAMILIES:
        marker = f"urn:crj:fan:{family}:{n}"
        centers = g.fresh(n)
        shared = g.fresh(9)
        private = [g.fresh(4) for _ in centers] if family == "fresh" else []
        # A two-hop witness, a second direct route, and one genuine return.
        # The other members have no outgoing edge under the tested relation.
        reachable = set()
        for members in private or [shared]:
            a, b, c = members[:3]
            via, = g.fresh(1)
            g.edges.update(((a, via), (via, b), (a, b), (c, c)))
            reachable.update(((a, b), (c, c)))
        groups = []
        for i, center in enumerate(centers):
            if family == "singleton":
                members = [shared[i % 8]]
            elif family == "fresh":
                members = private[i]
            elif family == "subset" and i % 4:
                sets = ((0, 1, 2, 6), (0, 2, 3), (0, 1, 4, 5, 7))
                members = [shared[j] for j in sets[i % 4 - 1]]
            elif family == "wide":
                members = shared
            elif family == "nullable":
                members = shared[:4]
            else:
                members = shared[:8]
            groups.append((center, members))
        yield family, marker, groups, reachable


def write_cases(g, sizes, folder, canonical, digest):
    extra, tests = [], []
    for n in sizes:
        for family, p, groups, reachable in fixtures(g, n):
            name = f"fan-{family}-{n}"
            plus = family != "nullable"
            inverse = family == "reverse"
            pred = f"(^<{EDGE}>)" if inverse else f"<{EDGE}>"
            operator = "+" if plus else "*"
            query = (f"SELECT ?c ?s ?t WHERE {{ ?c <{p}> ?t . ?c <{p}> ?s . "
                     f"?s {pred}{operator} ?t }} ORDER BY ?c ?s ?t").encode()
            bindings, pairs = [], set()
            rows = 0
            for center, members in groups:
                extra.extend((node(center), p, node(m)) for m in members)
                rows += len(members)**2
                for s in members:
                    for t in members:
                        pairs.add((s, t))
                        forward = (t, s) if inverse else (s, t)
                        if forward in reachable or (s == t and not plus):
                            bindings.append({k: dict(type="uri", value=node(v))
                                             for k, v in zip(("c", "s", "t"), (center, s, t), strict=True)})
            variables = ["c", "s", "t"]
            doc = json.dumps(dict(head=dict(vars=variables), results=dict(bindings=bindings))).encode()
            (folder / (name + ".rq")).write_bytes(query)
            tests.append(dict(id=name, family=family, n=n, query_sha256=digest(query),
                              variables=variables, eligible=True, plus=plus, inverse=inverse,
                              predicate_known=True, typed=canonical(doc, False), ordered=canonical(doc, True),
                              rows=rows, pairs=len(pairs)))
    return tests, extra
