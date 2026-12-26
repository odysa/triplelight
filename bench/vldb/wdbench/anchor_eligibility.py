"""Static projected reverse-star eligibility on the frozen SELECT-* grammar."""

from collections import Counter, defaultdict

from docs.vldb.injection import grammar
from docs.vldb.output_limits.costs import ROWS
from audit_pack import require

NODE_LIMIT = 1 << 18


def link(path):
    if path[0] == "label":
        return path[1], False
    if path[0] == "inverse" and path[1][0] == "label":
        return path[1][1], True
    return None


def steps(case):
    """Match translate_path: split sequences, reverse direct links, keep other operators intact."""

    def split(left, path, right):
        if path[0] == "sequence":
            # Only one hidden slot is possible in the admitted two-step form.
            yield from split(left, path[1], b"?hidden")
            yield from split(b"?hidden", path[2], right)
        else:
            yield left, path, right

    for left, tokens, right in grammar.path_tokens(
        case.query.removeprefix(b"SELECT * WHERE { ").removesuffix(b" }")
    ):
        if len(tokens) == 1 and grammar.variable(tokens[0]):
            yield left, ("variable",), right
        else:
            yield from split(left, grammar.syntax(tokens), right)


def prefix(atom):
    left, path, right = atom
    direct = link(path)
    if direct and left != right and grammar.variable(left) and grammar.variable(right):
        predicate, inverse = direct
        return predicate, left if inverse else right


def closure(atom):
    left, path, right = atom
    while path[0] == "inverse":
        left, path, right = right, path[1], left
    if path[0] not in ("star", "plus"):
        return
    inner = path[1]
    inverse = False
    while inner[0] == "inverse":
        inner, inverse = inner[1], not inverse
    if inner[0] == "label":
        predicate = inner[1]
        if inverse:
            left, right = right, left
        if grammar.variable(left) and not grammar.variable(right):
            return (predicate, right), left, path[0]


def projected(atoms):
    if len(atoms) == 2:
        edge, tail = prefix(atoms[0]), closure(atoms[1])
        if edge and tail and edge[1] == tail[1] and tail[2] == "star":
            return edge[0], tail[0]


def discovery(edges, stars, plus):
    """Certify the initial walk only, assuming resolved links and >=32 MiB available."""
    if edges is None:
        return "unknown"
    limit = min(edges // 16, NODE_LIMIT)
    if limit < 4:
        return "too_few_edges"
    # A positive closure is missing at most the identity. A star includes
    # the anchor even if the anchor is absent from the graph.
    if stars is not None:
        require(stars >= 1 and (plus is None or stars in (plus, plus + 1)), "conflicting closure sizes")
        low = high = stars
    elif plus is not None:
        low, high = max(1, plus), plus + 1
    else:
        return "unknown"
    if low > limit:
        return "must_stop"
    # Every scanned edge is internal to the reverse closure. An RDF graph
    # has at most one such edge per ordered pair for a fixed label.
    if high <= limit and high * high <= 8 * limit:
        return "must_finish"
    return "unknown"


def summarize(cases, proofs, states):
    counts, joined = {}, {}
    for case in cases:
        if case.category not in ("paths", "c2rpqs", "single_bgps"):
            continue
        atoms = list(steps(case))
        pair = projected(atoms)
        if pair:
            joined[case.key] = pair
        if len(atoms) != 1 or proofs[case.key].exact is None:
            continue
        edge, tail = prefix(atoms[0]), closure(atoms[0])
        if edge or tail:
            key = ("edge", edge[0]) if edge else (tail[2], tail[0])
            n = proofs[case.key].exact
            require(counts.setdefault(key, n) == n, "conflicting standalone counts")

    by_projection, by_result = defaultdict(Counter), defaultdict(Counter)
    stops, refusals = [], []
    for key, (p, q) in joined.items():
        size = proofs[key]
        require(size.floor() is not None, "unresolved projected output")
        over = size.floor() > ROWS
        statuses = states[key]
        require(all(over == (s != "verified_match") for s in statuses), "changed anchor delivery partition")
        if all(s == "unsupported/memory_limit" for s in statuses):
            refusals.append(key)
        reason = "matched" if not over else "threshold" if size.exact is None else "exact_over"
        by_projection[key.split("/")[0]][reason] += 1
        state = discovery(counts.get(("edge", p)), counts.get(("star", q)), counts.get(("plus", q)))
        by_result["over" if over else "matched"][state] += 1
        if state == "must_stop":
            stops.append(key)
    return dict(
        candidates=len(joined),
        outputs=by_projection,
        discovery=by_result,
        available_bytes_at_least=NODE_LIMIT * 128,
        must_stop=stops,
        memory_limit_all_schedules=refusals,
    )
