"""Independent bag and page semantics for the synthetic two-edge fixture.

Only standard-library imports. No engine, term dictionary or physical index.
The public check(case, rows) raises ValueError on any mismatch.
"""

from collections import Counter
from typing import NamedTuple


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


# The concrete predicate tables are disjoint. 'o' denotes outgoing from
# the shared variable, 'i' incoming. Repeated stars share the same table
# and leaf namespace. For a repeated path, leaf namespaces stay disjoint.
TINY = ((0, 2), (2, 1), (4, 3), (0, 0), (3, 4), (1, 0))
HUB = 4097
HUGE = 1 << 21
SCATTER = 64 * 1024 * 1024


class Family(NamedTuple):
    directions: str
    degrees: tuple
    repeated: bool = False

    @property
    def same_star(self):
        return self.repeated and self.directions[0] == self.directions[1]


FAMILIES = {
    "out": Family("oo", TINY),
    "in": Family("ii", TINY),
    "path": Family("io", TINY),
    "rev": Family("oi", TINY),
    "chain": Family("io", TINY, True),
    "void": Family("oi", ((0, 9), (7, 0))),
    "balanced": Family("oo", ((384, 384),)),
    "square": Family("ii", ((384, 384),), True),
    "ones": Family("oo", ((1, 1),) * 4096),
    "round": Family("ii", ((1024, 1024),) * 64),
    "hub": Family("oo", ((HUB, HUB),), True),
    "large": Family("ii", ((HUGE, HUGE),), True),
}


class Question(NamedTuple):
    family: str
    projection: str
    offset: int
    limit: int
    kind: str = "plain"
    scope: str = "small"


def stress(family, projection, offset, limit=127):
    return Question(family, projection, offset, limit, scope="stress")


QUESTIONS = {
    "out-full": Question("out", "acb", 0, 127),
    "in-unbound": Question("in", "bcau", 0, 127),
    "path-leaves": Question("path", "ba", 0, 127),
    "rev-project": Question("rev", "b", 0, 127),
    "chain-repeat": Question("chain", "acb", 0, 127),
    "center-bag": Question("out", "c", 0, 127),
    "all-unbound": Question("path", "u", 3, 11),
    "out-last": Question("out", "acb", 23, 7),
    "empty-join": Question("void", "acb", 0, 11),
    "equal-wrap": Question("balanced", "bca", 384 * 185 - 3, 17),
    "equal-center": Question("balanced", "c", 384 * 384 - 18, 23),
    "diagonal": Question("square", "ab", 384 * 384 - 3, 23),
    "thin-projection": Question("balanced", "a", 383, 127),
    "singletons": Question("ones", "cab", 4096 - 127, 127),
    "filter-control": Question("out", "acb", 0, 127, "filter"),
    "distinct-control": Question("out", "c", 0, 127, "distinct"),
    "order-control": Question("in", "abc", 3, 8, "order"),
    "optional-control": Question("path", "acb", 0, 127, "optional"),
    "missing-control": Question("out", "acb", 0, 127, "missing"),
    "hub-first": stress("hub", "acb", 0),
    "hub-wrap": stress("hub", "acb", (HUB // 2) * HUB - 3),
    "hub-tail": stress("hub", "acb", HUB * HUB - 3),
    "hub-beyond": stress("hub", "acb", HUB * HUB + 17),
    "hub-center": stress("hub", "c", HUB * HUB - 127),
    "scatter-in": stress("round", "acb", SCATTER - 127),
    "scatter-center": stress("round", "c", SCATTER - 127),
    "large-first": stress("large", "acb", 0),
    "large-middle": stress("large", "acb", HUGE * HUGE // 2),
    "large-wrap": stress("large", "acb", HUGE * HUGE // 2 - 2),
    "large-tail": stress("large", "acb", HUGE * HUGE - 3),
    "large-beyond": stress("large", "acb", HUGE * HUGE + 1),
    "large-center": stress("large", "c", HUGE * HUGE - 127),
}


def identifier(family, role, ordinal):
    return f"urn:tl:{family}:{role}{ordinal:07d}"


def predicate(family, right):
    suffix = "q" if right and not FAMILIES[family].repeated else "p"
    return f"urn:tl:{family}:{suffix}"


def query(q):
    family = FAMILIES[q.family]
    terms = []
    for i, name in enumerate("ab"):
        pred = predicate(q.family, i)
        if i == 1 and q.kind == "missing":
            pred = "urn:tl:absent:p"
        s, o = ("c", name) if family.directions[i] == "o" else (name, "c")
        terms.append(f"?{s} <{pred}> ?{o}")
    if q.kind == "optional":
        terms[1] = "OPTIONAL { " + terms[1] + " }"
    body = " . ".join(terms)
    if q.kind == "filter":
        body += " FILTER(sameTerm(?c, <" + identifier(q.family, "c", 2) + ">))"
    order = " ORDER BY STR(?c) STR(?a) STR(?b)" if q.kind == "order" else ""
    modifier = "DISTINCT " if q.kind == "distinct" else ""
    variables = " ".join("?" + name for name in q.projection)
    return (f"SELECT {modifier}{variables} WHERE {{ {body} }}{order}"
            f" LIMIT {q.limit} OFFSET {q.offset}")


def blocks(q):
    """Yield the flat bag sizes by center, before the slice."""
    if q.kind == "missing":
        return
    for i, (a, b) in enumerate(FAMILIES[q.family].degrees):
        if q.kind == "filter" and i != 2:
            continue
        size = a * (max(1, b) if q.kind == "optional" else b)
        if size:
            yield i, a, b, (1 if q.kind == "distinct" else size)


def page(q):
    """One legal center-major page. This does not prescribe a SPARQL order."""
    family = FAMILIES[q.family]
    count, out = 0, []
    for c, _, b, size in blocks(q):
        start = max(0, q.offset - count)
        stop = min(size, q.offset + q.limit - count)
        count += size
        for i in range(start, stop):
            left, right = divmod(i, max(1, b))
            n = len(family.degrees)
            vals = {
                "c": identifier(q.family, "c", c),
                "a": identifier(q.family, "a", c + left * n),
                "b": identifier(q.family, "a" if family.same_star else "b",
                                c + right * n) if b else None,
                "u": None,
            }
            out.append([vals[v] for v in q.projection])
    return count, out


def question(case_id):
    q = QUESTIONS[case_id]
    count, expected = page(q)
    domain = FAMILIES[q.family].degrees
    if (not expected or q.kind == "order" or q.projection == "u"
            or (q.projection == "c" and len(domain) == 1)):
        mode = "exact"
    elif len(expected) == count:
        mode = "bag"
    else:
        mode = "membership"
    return dict(id=case_id, text=query(q), variables=list(q.projection),
                expected=expected, eligibility=(q.kind == "plain"),
                oracle=mode, offset=q.offset, limit=q.limit, total=count, scope=q.scope)


def decode(family, role, term):
    require(isinstance(term, str), "missing bound term")
    prefix = f"urn:tl:{family}:{role}"
    digits = term[len(prefix):]
    require(term.startswith(prefix) and len(digits) == 7 and digits.isascii()
            and digits.isdecimal(), "invalid binding or wrong namespace")
    return int(digits)


def multiplicity(q, row):
    """Invert projected names independently of any proposed rank order."""
    family = FAMILIES[q.family]
    width = len(family.degrees)
    vals = dict(zip(q.projection, row, strict=True))
    if vals.get("u") is not None or q.kind == "missing":
        return 0
    centers = set()
    if "c" in vals:
        centers.add(decode(q.family, "c", vals["c"]))
    ranks = {}
    for var in ("a", "b"):
        if var not in vals:
            continue
        if var == "b" and q.kind == "optional" and vals[var] is None:
            continue
        role = "a" if family.same_star else var
        rank, center = divmod(decode(q.family, role, vals[var]), width)
        ranks[var] = rank
        centers.add(center)
    if len(centers) > 1:
        return 0
    available = 0
    for c in (centers if centers else range(width)):
        if c >= width or (q.kind == "filter" and c != 2):
            continue
        a, b = family.degrees[c]
        if not a or ("a" in ranks and ranks["a"] >= a):
            continue
        if q.kind == "optional" and "b" in vals and (vals["b"] is None) != (b == 0):
            continue
        if ("b" in ranks and ranks["b"] >= b) or (not b and q.kind != "optional"):
            continue
        if q.kind == "distinct":
            return 1
        available += (1 if "a" in ranks else a) * (1 if "b" in ranks else max(1, b))
    return available


def check(case, rows):
    """Verify exactly whether rows form a legal page of this SPARQL query.

    rows contains projected columns in case["variables"] order, using full
    IRIs without angle brackets and None for unbound slots. An unordered
    page may be any subbag of the required cardinality, in any order.
    """
    require(isinstance(case, dict), "case object required")
    key = case.get("id")
    require(isinstance(key, str) and key in QUESTIONS, "unknown case")
    trusted = question(key)
    require(all(k in case and case[k] == v for k, v in trusted.items()),
            "fixture differs from registered case")
    q = QUESTIONS[key]
    n = min(q.limit, max(0, trusted["total"] - q.offset))
    require(isinstance(rows, (list, tuple)) and len(rows) == n, "wrong page length")
    bag = Counter()
    for row in rows:
        require(isinstance(row, (list, tuple)) and len(row) == len(q.projection),
                "wrong projected width")
        require(all(v is None or isinstance(v, str) for v in row), "term must be IRI or null")
        bag[tuple(row)] += 1
    for row, count in bag.items():
        require(count <= multiplicity(q, row), "row exceeds projected bag multiplicity")
    if trusted["oracle"] == "exact":
        require([list(row) for row in rows] == trusted["expected"], "wrong ordered page")
    elif trusted["oracle"] == "bag":
        require(bag == Counter(map(tuple, trusted["expected"])), "wrong complete bag")


def joint_witness(pages):
    """Reconstruct a single unknown permutation from one or more page slices.

    Each item is (case, rows) from the same repeated-predicate star on a
    single center, same snapshot and access plan. Either orientation of the
    two roles is tested. Return a mapping from each viable outer role to
    the observed leaf ranks. An empty mapping is a physical discrepancy,
    not a SPARQL rejection. No array proportional to degree is allocated.
    """
    witnesses = {"a": ({}, {}), "b": ({}, {})}
    selected = None
    for case, rows in pages:
        check(case, rows)
        q = QUESTIONS[case["id"]]
        family = FAMILIES[q.family]
        require(family.same_star and len(family.degrees) == 1 and
                {"a", "b"}.issubset(q.projection), "requires both leaves of one repeated star")
        require(selected in (None, q.family), "incompatible rank domains")
        selected = q.family
        n = family.degrees[0][0]
        for outer in list(witnesses):
            inner = "b" if outer == "a" else "a"
            forward, inverse = witnesses[outer]
            good = True
            for i, row in enumerate(rows, q.offset):
                pos = dict(zip(q.projection, row, strict=True))
                for rank, value in zip(divmod(i, n), [pos[outer], pos[inner]], strict=True):
                    if (forward.setdefault(rank, value) != value or
                            inverse.setdefault(value, rank) != rank):
                        good = False
            if not good:
                del witnesses[outer]
    require(selected is not None, "at least one page required")
    return {outer: pair[0] for outer, pair in witnesses.items()}


def rank_witness(case, rows):
    """Return possible outer roles for one repeated-predicate single-center page."""
    return set(joint_witness([(case, rows)]))
