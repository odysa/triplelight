"""Ordered binary RDF relations. Each positive reference is a formula over role numbers."""

from io import BytesIO
from suite import require

# (name, number of ancestors, number of children, variant, timed stratum)
FAMILIES = (
    ("nested0032", 1, 30, "plain", "scale"),
    ("nested0128", 1, 126, "plain", "scale"),
    ("nested0512", 1, 510, "plain", "scale"),
    ("nested1024", 1, 1022, "plain", "scale"),
    ("cut08", 8, 256, "plain", "cut08"),
    ("cut09", 9, 256, "plain", "cut09"),
    ("reverse", 1, 126, "reverse", "permutation"),
    ("gapped", 1, 126, "gaps", "outsiders"),
    ("closed", 9, 256, "negative", "closed"),
    ("rootfirst", 1, 126, "rotate", None),
    ("cut07", 7, 64, "plain", None),
    ("cut10", 10, 64, "plain", None),
    ("cut33", 33, 64, "plain", None),
    ("permuted08", 8, 65, "rotateprefix", None),
    ("permuted09", 9, 65, "rotateprefix", None),
    ("backedge", 8, 65, "backedge", None),
    ("gapped09", 9, 63, "gaps", None),
)
# -1 is an external subject. -2 is an external sink.
SMALL = {
    "slottrap": (
        ((0, 1), (0, 2), (0, 5), (1, -2), (3, 3), (3, 5)),
        ((-1, 0), (2, 1), (2, 2), (4, 1), (4, 3), (5, 3), (5, 4)),
        (2, 3, 4, 5),
    ),
    "selftrap": (((0, 1), (0, 2), (1, -2)), ((-1, 0), (2, 1), (2, 2)), (2,)),
    "physical": (((0, 1), (0, 2), (0, 3), (1, -2), (3, 1), (3, 3)), ((2, -2), (-1, 0)), (3,)),
    "shortcut": (((0, 1), (0, 2), (0, 3), (1, 0), (2, 1), (2, 3)), ((3, 0),), (0, 1, 2, 3)),
}


def code(i):
    return 0 if i == -1 else 9999 if i == -2 else 4 * i + 2


def component(k, m, variant):
    n = k + 1 + m
    require(n <= 1024 and k >= 1 and m >= 2, "shape")
    labels = list(range(n))
    if variant == "rotate":
        labels = [n - 1, *range(n - 1)]
    elif variant == "reverse":
        labels.reverse()
    elif variant == "rotateprefix":
        labels[1 : k + 1] = reversed(labels[1 : k + 1])
    v = [code(i) for i in labels]
    arcs = {}

    def add(x, arm, y):
        arcs.setdefault((x, arm), []).append(y)

    add(code(-1), 1, v[0])
    add(v[0], 0, code(-2))
    for i in range(k):
        add(v[i], 0, v[i + 1])
    for i in range(k + 1, n):
        add(v[k], 0, v[i])
        if variant == "negative":
            add(v[i], 1, code(-2))
        if variant != "negative" and i == k + 1:
            add(v[i], 1, v[k])
        else:
            arcs.setdefault((v[i], 1), []).extend(v[k + 1 : i])
        if variant == "gaps":
            add(v[i], 1, v[i] + 1)
            if i + 1 < n:
                add(v[i], 1, v[i + 1] + 1)
            add(v[i] - 1, 0, v[i])
    if variant == "backedge":
        add(v[-1], 1, v[2])
    truth = [] if variant == "negative" else sorted(v[2 if variant == "backedge" else k :])
    return arcs, truth


def relations():
    for name, k, m, variant, kind in FAMILIES:
        arcs, truth = component(k, m, variant)
        yield name, arcs, truth, kind
    for name, (left, right, answer) in SMALL.items():
        arcs = {}
        for arm, values in enumerate((left, right)):
            for x, y in values:
                arcs.setdefault((code(x), arm), []).append(code(y))
        yield name, arcs, list(map(code, answer)), None


def prepare():
    data, cases = BytesIO(), {}
    # Start all endpoint merges strictly below the first relevant term.
    data.write(b"<urn:a:a> <urn:a:b> <urn:a:c> .\n")
    for idx, (name, arcs, answer, kind) in enumerate(relations()):
        start = f"<urn:b:{idx:02d}:"

        def vertex(x):
            return start + f"{x:04}>"

        labels = [start + label + ">" for label in "pq"]
        domain = {x for x, arm in arcs}
        incoming = {y for values in arcs.values() for y in values}
        terms = {i: vertex(i).encode() for i in domain | incoming}
        for x, arm in sorted(arcs):
            head = terms[x] + b" " + labels[arm].encode() + b" "
            values = sorted(arcs[x, arm])
            require(values and len(set(values)) == len(values), "missing or duplicate neighbor")
            for y in values:
                data.write(head + terms[y] + b" .\n")
        for rank in (0, 1):
            a, b = labels[rank], labels[1 - rank]
            key = name + ("_swapped" if rank else "")
            cases[key] = dict(
                query=f"SELECT ?x WHERE {{ ?x ({a}|{b})+ ?x . }} ORDER BY ?x",
                expected=list(map(vertex, answer)),
                order=True,
                policy="on",
                group=kind,
                stats=dict(arms=2, candidates=len(domain & incoming), rows=len(answer)),
            )
    return data.getvalue(), cases
