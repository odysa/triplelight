"""Enumerate small public SELECT bags independently of the numeric subject projection."""

from . import model
from factor_scope import parse, require

X, Y, Z, W, M = (f"?x{i}".encode() for i in range(5))
A, B, C, K, P, Q, R, DECOY = (f"<https://example.org/{key}>".encode() for key in "abckpqrw")


def document(required, arms):
    return model.select(required, arms)


def matches(query, graph):
    """Explicitly enumerate every mapping, preserving failed right operands."""
    mandatory, arms = parse(query)
    require(isinstance(graph, set) and all(len(a) == 1 and not nested for a, nested in arms))
    require(all(not p.startswith(b"?") for _, p, _ in mandatory + [a[0] for a, _ in arms]))
    rows = [{}]
    for (s, p, o), left in [(t, False) for t in mandatory] + [(a[0], True) for a, _ in arms]:
        output = []
        for row in rows:
            prior = len(output)
            for u, q, v in graph:
                if p != q:
                    continue
                extended = dict(row)
                for token, value in ((s, u), (o, v)):
                    term = extended.setdefault(token, value) if token.startswith(b"?") else token
                    if term != value:
                        break
                else:
                    output.append(extended)
            if left and prior == len(output):
                output.append(row)
        rows = output
    return rows


def examples():
    edge, step = (X, P, Y), (Y, Q, Z)
    start = [(X, K, C)]
    yield "ordinary", document(start, [edge, step])
    yield "reversed", document(start, [edge, (Z, Q, Y)])
    yield "long", document(start, [edge, step, (Z, R, W)])
    yield "reused", document(start, [edge, (Y, P, Z)])
    yield "bound_only", document(start, [edge, (X, P, C), step])
    yield "repeated", document(start, [edge, (X, P, M), step])
    yield "private", document(start + [(X, P, M)], [edge, step])
    yield "interleaved", document(start, [edge, (X, R, W), step, (W, Q, M)])
