"""A BGP or explicit VALUES produces the same n-by-(n+1) demands."""
from families import EDGE, node

LEFT, RIGHT = "urn:crj:left", "urn:crj:right"


def fixtures(graph, sizes):
    tests, extra = [], []
    for n in sizes:
        left, middle, right = graph.fresh(n), graph.fresh(n), graph.fresh(n + 1)
        marker = f"urn:crj:bucket{n}"
        extra.extend((node(s), LEFT, marker) for s in left)
        extra.extend((node(t), RIGHT, marker) for t in right)
        # Each source has three walks to two targets. Two of the walks
        # reach the diagonal pair, which a Boolean closure emits only once.
        for i, (s, m) in enumerate(zip(left, middle)):
            graph.edges.update(((s, m), (s, right[i]), (m, right[i]), (m, right[i + 1])))
        tests.append((n, left, right, marker))
    return tests, extra


def cases(tests):
    for n, left, right, marker in tests:
        cells = " ".join(f"(<{node(s)}> <{node(t)}>)" for s in left for t in right)
        inputs = {
            "join": f"?s <{LEFT}> <{marker}> . ?t <{RIGHT}> <{marker}> .",
            "values": f"VALUES (?s ?t) {{ {cells} }}",
        }
        # Direct formula independent of the generator's graph interpreter.
        hits = [dict(s=dict(type="uri", value=node(s)), t=dict(type="uri", value=node(t)))
                for i, s in enumerate(left) for t in right[i:i + 2]]
        number = dict(type="literal", value=str(2 * n), datatype="http://www.w3.org/2001/XMLSchema#integer")
        for count in (False, True):
            projection = "(COUNT(*) AS ?count)" if count else "?s ?t"
            for producer, prefix in inputs.items():
                family = f"rectangle-{producer}" + ("-count" if count else "")
                query = f"SELECT {projection} WHERE {{ {prefix} ?s <{EDGE}>+ ?t }}".encode()
                expected = [{"count": number}] if count else hits
                metadata = dict(family=family, n=n, variables=["count"] if count else ["s", "t"],
                                eligible=True, plus=True, inverse=False, predicate_known=True,
                                rows=n * (n + 1), sources=n, targets=n + 1, pairs=n * (n + 1),
                                source_degree_sum=2 * n, target_degree_sum=3 * n)
                yield metadata, query, expected
