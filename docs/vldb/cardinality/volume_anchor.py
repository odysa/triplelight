"""Small public SPARQL packet for the treatment of anchors outside nodes(G)."""
from dataclasses import dataclass

from .capture import canonical
from .volume_peer import key
from prepare import digest

P, Q = "<urn:p>", "<urn:q>"
M, N = "<urn:missing>", "<urn:other>"
UNRELATED = "<urn:r>"
BASE = [("<urn:a>", P, "<urn:b>"), ("<urn:b>", Q, "<urn:a>")]
GRAPHS = {"outside": BASE, "active": BASE + [(x, UNRELATED, x) for x in (M, P)]}

# Explicit counts assigned by hand. Each expression has columns M, B, A.
# M holds when exactly one endpoint is the missing term, B when both
# are that term, A after it becomes an isolated node under p and q.
FORMS = (
    ("direct", "p", 0, 0, 0),
    ("star", "p*", 1, 1, 1),
    ("optional", "p?", 1, 1, 1),
    ("positive", "p+", 0, 0, 0),
    ("empty-step", "(p*)+", 1, 1, 1),
    ("choice", "(p*|q?)", 2, 2, 2),
    ("choice-plus", "(p*|q?)+", 1, 1, 1),
    ("sequence", "p*/q*", 0, 1, 1),
    ("inverse", "^(p*/q*)", 0, 1, 1),
    ("sequence-plus", "(p*/q*)+", 0, 0, 1),
    ("inverse-body", "(^(p*/q*))+", 0, 0, 1),
    ("inverse-plus", "^((p*/q*)+)", 0, 0, 1),
    ("nested", "((p*/q*)+)+", 0, 0, 1),
    ("sequence-star", "(p*/q*)*", 1, 1, 1),
    ("sequence-optional", "(p*/q*)?", 1, 1, 1),
    ("three", "p*/q*/p*", 0, 0, 1),
    ("outer-choice", "(p*/q*|p*)", 1, 2, 2),
    ("surviving", "((p*/q*)+|p*|q?)", 2, 2, 3),
    ("four", "^((p*|q?)/(q*|p?))", 0, 4, 4),
    ("hidden-plus", "((p*/q*)+|q*)/p*", 0, 1, 2),
    ("positive-choice", "((p*/q*)+|q*)+", 1, 1, 1),
    ("partly-optional", "(p?/^q*)+", 0, 0, 1),
)


@dataclass(frozen=True)
class Request:
    label: str
    query: str
    names: tuple[str, ...]
    value: str
    expected: int

    def typed(self, count):
        return key(list(self.names), [{v: self.value for v in self.names}] * count)


def scenarios(path, term, m, b, active):
    values = f"VALUES ?x {{ {term} }}"
    left, right = f"{term} {path} ?x", f"?x {path} {term}"
    yield "left", "*", left, ("?x",), m
    yield "right", "*", right, ("?x",), m
    yield "ground", "*", f"{term} {path} {term}", (), b
    yield "distinct", "*", f"{term} {path} {N}", (), 0
    yield "bound", "*", f"VALUES ?x {{ {term} {term} }} {right}", ("?x",), 2 * m
    yield "columns", "*", f"{values} ?x {path} ?y", ("?x", "?y"), active
    yield "filter", "*", f"{right} FILTER(sameTerm(?x, {term}))", ("?x",), m
    opt = f"VALUES ?tag {{ {term} }} OPTIONAL {{ {left} }} FILTER(!BOUND(?x))"
    yield "fallback", "?tag", opt, ("?tag",), int(not m)
    exists = f"VALUES ?tag {{ {term} }} FILTER EXISTS {{ {right} }}"
    yield "exists", "?tag", exists, ("?tag",), int(m > 0)


def requests(graph, *, grounded_step=False):
    """Change only the reading of the first traversal inside positive repetition."""
    if graph not in GRAPHS:
        raise ValueError("unknown graph")
    for tag, anchor in (("missing", M), ("predicate", P)):
        for name, text, m, b, a in FORMS:
            if grounded_step and name in ("sequence-plus", "inverse-body", "inverse-plus", "nested",
                                          "partly-optional", "surviving"):
                m, b = a, a
            if grounded_step and name == "hidden-plus":
                b = 2
            path = "".join({"p": P, "q": Q}.get(symbol, symbol) for symbol in text)
            counts = (a, a, a) if graph == "active" else (m, b, 0)
            for label, select, body, names, expected in scenarios(path, anchor, *counts):
                query = f"SELECT {select} WHERE {{ {body} }}"
                yield Request(f"{tag}/{name}/{label}", query, names, anchor, expected)


def serialized(db):
    return "".join(" ".join(t) + " .\n" for t in db).encode()


def pin(cases):
    return digest(canonical([[q.label, q.query, q.typed(q.expected)] for q in cases]))
