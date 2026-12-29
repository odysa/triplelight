"""Independent positive path model for the pinned ten-profile synthetic matrix."""

from array import array
from collections import Counter, defaultdict, deque
from hashlib import sha256, file_digest
from io import BytesIO
import json
from pathlib import Path
import re
import sys

from predict import predict
from sparse import ranked

HERE = Path(__file__).resolve().parent
NAMESPACE = "https://example.org/union/"
SUITE = "b4d8a60f5cba6d58018964477555b62782ff12d0d81c6a4f9c5c75fc818411e5"
MATRIX = "5a2f2ca081e91abc6b2cda94cbebd5e40a95688129847f1db337f95547696d95"
SLICES = {"slice": "base", "slice_swapped": "swapped"}
ALPHABET = re.compile(re.escape(NAMESPACE) + r"[a-zA-Z0-9_-]+")
BODY_LIMIT = 32 << 20


def need(value, detail):
    if not value:
        raise ValueError(detail)


def digest(data):
    return sha256(data).hexdigest()


def file_hash(path):
    with path.open("rb") as src:
        return file_digest(src, "sha256").hexdigest()


def wire(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def parse(data):
    def distinct(items):
        obj = dict(items)
        need(len(items) == len(obj), "duplicate field")
        return obj

    def invalid(_):
        raise ValueError("nonfinite JSON")

    return json.loads(data.decode("utf-8"), object_pairs_hook=distinct, parse_constant=invalid)


def answer(data):
    """Restricted unary SRJ grammar. Preserve term kind and repeated blank identity."""
    need(0 < len(data) <= BODY_LIMIT, "response size")
    obj = parse(data)
    need(type(obj) is dict and set(obj) == {"head", "results"} and obj["head"] == {"vars": ["x"]},
         "projection")
    table = obj["results"]
    need(type(table) is dict and set(table) == {"bindings"}, "response envelope")
    rows = table["bindings"]
    need(type(rows) is list and len(rows) <= 100_000, "row limit")
    result = []
    for row in rows:
        need(type(row) is dict and set(row) == {"x"}, "row shape")
        cell = row["x"]
        need(type(cell) is dict and set(cell) == {"type", "value"}, "cell shape")
        kind, value = cell["type"], cell["value"]
        need(type(value) is str and value and value.isprintable() and not any(c.isspace() for c in value),
             "term text")
        if kind == "uri":
            need(ALPHABET.fullmatch(value), "IRI outside synthetic graph")
            result.append("<" + value + ">")
        else:
            need(kind == "bnode", "unexpected type")
            result.append("_:" + value)
    return result


def bag(rows):
    counts = Counter(rows)
    return (sorted((x, n) for x, n in counts.items() if x.startswith("<")),
            sorted(n for x, n in counts.items() if x.startswith("_:")))


def sequence(rows):
    aliases = {}
    return [aliases.setdefault(x, len(aliases)) if x.startswith("_:") else x for x in rows]


def score(key, rows, expected, orders):
    target = expected[key]
    equal = bag(target) == bag(rows)
    ordered = sequence(rows) == sequence(target)
    if key in SLICES:
        full = expected[SLICES[key]]
        need(len(set(full)) == len(full) == 5 and not bag(full)[1], "slice support")
        legal = len(rows) == 2 and Counter(rows) <= Counter(full)
    elif key == "ordered" or key in ("cap65535", "cap65536", "wide64", "wide40960", "star64"):
        legal = ordered
    else:
        legal = equal
    return dict(legal=legal, registered=equal and (key not in orders or ordered),
                rows=len(rows), bag=digest(wire(bag(rows))), sequence=digest(wire(sequence(rows))))


def cycles(forward, reverse):
    """Kosaraju using explicit finish markers, then a reverse flood in finish order."""
    seen = bytearray(len(forward))
    order = []
    for root in range(len(forward)):
        if seen[root]:
            continue
        work = [root]
        while work:
            v = work.pop()
            if v < 0:
                order.append(~v)
            elif not seen[v]:
                seen[v] = 1
                work.append(~v)
                work.extend(x for x in forward[v] if not seen[x])
    positive = set()
    for root in reversed(order):
        if not seen[root]:
            continue
        component = [root]
        seen[root] = 0
        for v in component:
            for x in reverse[v]:
                if seen[x]:
                    seen[x] = 0
                    component.append(x)
        if len(component) > 1 or root in forward[root]:
            positive.update(component)
    return positive


def longest(forward, reverse, loop):
    """Upper bound by source elimination after verifying the sole isolated loop."""
    need(forward[loop] == reverse[loop] == [loop], "loop isolation")
    indegree = array("I", map(len, reverse))
    queue = deque(i for i, degree in enumerate(indegree) if not degree)
    level = array("I", [1]) * len(forward)
    done = 0
    while queue:
        x = queue.popleft()
        done += 1
        for y in forward[x]:
            level[y] = max(level[y], level[x] + 1)
            indegree[y] -= 1
            if indegree[y] == 0:
                queue.append(y)
    need(done + 1 == len(forward), "nontrivial residual cycle")
    return max(level)


def iri(name):
    return "<" + NAMESPACE + name + ">"


class Graph:
    def __init__(self, raw):
        ids, edges = {}, defaultdict(list)
        previous = b""
        for line in BytesIO(raw):
            need(line > previous and line.endswith(b" .\n"), "input order or syntax")
            previous = line
            a, p, b, _ = line.decode("ascii").split()
            for t in (a, p, b):
                need((t.startswith("<") and t.endswith(">") and ALPHABET.fullmatch(t[1:-1]))
                     or re.fullmatch("_:[A-Z]", t), "unknown RDF symbol")
            name = p[len(NAMESPACE)+1:-1]
            need(p == iri(name), "non-IRI predicate")
            edges[name].append((ids.setdefault(a, len(ids)), ids.setdefault(b, len(ids))))
        self.ids = ids
        self.terms = list(ids)
        self.edges = dict(edges)

    def ranks(self):
        # External builds rank all serialized terms, including predicates.
        # Only order, gaps and the first key being greater than one matter.
        terms = sorted(set(self.terms).union(map(iri,self.edges)))
        rank = {term:i+(1<<60 if term.startswith("<") else 2<<60) for i,term in enumerate(terms)}
        return [rank[term] for term in self.terms]

    def walk(self, relations, boundary=None):
        """Every vertex of a positive closed walk has both a predecessor and a successor."""
        flags = bytearray(len(self.terms))
        for relation in relations:
            for u, v in relation:
                flags[u] |= 1
                flags[v] |= 2
        active = [i for i, flag in enumerate(flags) if flag == 3]
        index = array("i", [-1]) * len(flags)
        for i, v in enumerate(active):
            index[v] = i
        forward = [[] for _ in active]
        reverse = [[] for _ in active]
        for relation in relations:
            for u, v in relation:
                a, b = index[u], index[v]
                if a >= 0 and b >= 0:
                    forward[a].append(b)
                    reverse[b].append(a)
        found = cycles(forward, reverse)
        if boundary:
            key, depth, certificates = boundary
            loop = index[self.ids[iri("z-rank-0")]]
            need(found == {loop}, "positive return witness")
            d = longest(forward, reverse, loop)
            need(d == depth, "candidate depth")
            candidates = len(active)
            expected = 65535 if key.endswith("16") else 65536
            terms = [self.terms[x] for x in active]
            need(candidates == expected and max(terms) == iri("z-rank-0"), "terminal rank")
            need((iri("w-b") in terms) == (expected == 65536), "rank transition")
            # Pair an explicit lower-bound path with the independent upper bound.
            path = []
            for j in range(d):
                v = index[self.ids[iri(f"f{j//2:05d}-{1+j%2}")]]
                need(v >= 0 and (not path or v in forward[path[-1]]), "missing witness arc")
                path.append(v)
            need(len(set(path)) == len(path), "repeated path vertex")
            certificates[key] = dict(candidate_count=candidates, answer_rank=candidates, depth=d,
                                     selected_triples=sum(map(len, relations)),
                                     path_sha256=digest(witness_bytes(d)))
        return {active[i] for i in found}, len(active)


def witness_bytes(depth):
    rows = ["step\tiri\toutgoing_label\n"]
    for i in range(depth):
        label = "-" if i == depth-1 else ("pressure1" if i % 2 == 0 else "deep")
        rows.append(f"{i+1}\t{iri(f'f{i//2:05d}-{1+i%2}')}\t{label}\n")
    return "".join(rows).encode()


def verify_tails(g):
    ids = g.ids
    a, b, c, d, z = [ids[iri(x)] for x in ("w-a", "w-b", "w-c", "w-d", "z-rank-0")]
    for label, start in (("tail16", c), ("tail32", b)):
        need(set(g.edges[label]) == {(a, b), (start, d), (z, z)}, "tail rewiring")
    protected = {a, b, c, d, z}
    for name in ("pressure0", "pressure1", "deep", "flat"):
        need(all(x not in protected and y not in protected for x, y in g.edges[name]), "tail mixing")


def composed(a, b):
    # State 1 has consumed exactly one b of b/b. The product graph has two
    # states per participating node and never enumerates the b-by-b join.
    vertices = sorted({x for edge in a+b for x in edge})
    rank = {x: 2*i for i, x in enumerate(vertices)}
    edges = [[] for _ in range(2*len(vertices))]
    rev = [[] for _ in edges]
    for start, end, relation in ((0, 0, a), (0, 1, b), (1, 0, b)):
        for u, v in relation:
            x, y = rank[u] + start, rank[v] + end
            edges[x].append(y)
            rev[y].append(x)
    return {vertices[k//2] for k in cycles(edges, rev) if k % 2 == 0}


def controls(g, found):
    a, b = g.edges["a"], g.edges["b"]
    center = g.ids[iri("a")]
    predecessors = defaultdict(list)
    for u, v in a+b:
        predecessors[v].append(u)
    work = predecessors[center][:]
    positive = set()
    while work:
        v = work.pop()
        if v not in positive:
            positive.add(v)
            work.extend(predecessors[v])
    values = [g.ids[iri(x)] for x in ("a", "a", "tail", "z", "root")]
    return dict(constant=positive, single=g.walk([b])[0],
                inverse_arm=g.walk([a, [(v, u) for u, v in b]])[0],
                sequence=composed(a, b), selective=found & {center},
                prebound=[x for x in values if x in found])


def solve(data, cases, pressure, depth):
    g = Graph(data)
    alphabet = dict(base="a b", swapped="b a", duplicate="a b a absent", outer_reverse="a b",
                    ordered="b a", one_resolved="a absent", missing="absent unknown")
    if depth:
        verify_tails(g)
        for layout in ("flat", "deep"):
            for width in ("16", "32"):
                alphabet[f"boundary_{layout}{width}"] = f"pressure0 pressure1 {layout} tail{width}"
    elif pressure:
        alphabet.update(pressure_empty="pressure0 pressure1", pressure_ring="pressure0 pressure1 ring",
                        pressure_ring_first="ring pressure0 pressure1")
    else:
        eight = " ".join(f"arm{i}" for i in range(8))
        alphabet.update(blank_mixed="blank0 blank1", no_candidates="sink0 sink1",
                        mixed="mix0 mix1", mixed_reverse="mix1 mix0", skew="hub0 hub1",
                        acyclic="dag0 dag1", dense="dense0 dense1", eight=eight,
                        eight_effective=eight+" arm2 absent", nine=eight+" arm8")
    results, stats, certs = {}, {}, {}
    cache, counts, inverse, ranks = {}, {}, {}, g.ranks()
    for key, labels in alphabet.items():
        names = labels.split()
        path = "(" + "|".join(map(iri, names)) + ")+"
        if key == "outer_reverse":
            path = "^(" + path + ")"
        need(f"?x {path} ?x ." in cases[key]["query"], "operator mapping")
        resolved = tuple(dict.fromkeys(x for x in names if x in g.edges))
        relations = [g.edges[x] for x in resolved]
        boundary = None
        if key.startswith("boundary_"):
            target = 2 if "flat" in key else depth
            need(type(cases[key]["depth"]) is int and cases[key]["depth"] == target, "claimed depth")
            boundary = key, target, certs
        if frozenset(resolved) not in cache:
            # Transposition preserves the set of positive diagonal entries.
            cache[frozenset(resolved)] = g.walk(relations, boundary)
        hits, n = cache[frozenset(resolved)]
        if len(resolved)==2:
            if resolved not in counts:
                counts[resolved] = predict(ranks,relations,hits)
            need(counts[resolved]["candidate_count"] == n, "candidate census")
            certs[key] = counts[resolved]
        if resolved and len(resolved) <= 8:
            signature = frozenset(resolved)
            if signature not in inverse:
                inverse[signature] = ranked(ranks, relations, hits)
            certs[key] = dict(certs.get(key, {}), **inverse[signature])
            if boundary:
                certs[key]["structure"] = "chains"
        stats[key] = dict(arms=len(resolved), candidates=n, rows=len(hits))
        first = {}
        for edges in relations:
            subjects = {u for u, _ in edges if u in hits}
            for u in sorted(subjects, key=lambda i: (g.terms[i].startswith("_:"), g.terms[i])):
                first[u] = None
        need(first.keys() == hits, "unemitted SCC")
        results[key] = sorted(hits, key=g.terms.__getitem__) if key == "ordered" else list(first)
    if depth:
        paths = [w for w in certs.values() if "depth" in w]
        need(len(paths) == 4 and {c["selected_triples"] for c in paths} == {98303+depth//2},
             "unbalanced edge counts")
        for label, start in (("pressure1", 0), ("deep", 1)):
            required = set()
            for j in range(start, depth-1, 2):
                left = g.ids[iri(f"f{j//2:05d}-{j%2+1}")]
                right = g.ids[iri(f"f{(j+1)//2:05d}-{(j+1)%2+1}")]
                required.add((left, right))
            required.difference_update(g.edges[label])
            need(not required, "wrong witness predicate")
    for key, base in SLICES.items():
        results[key] = results[base][1:3]
        stats[key] = stats[base]
        certs[key] = certs[base]
    results.update(controls(g, set(results["base"])))
    if not pressure and not depth:
        starts = set(results["blank_mixed"])
        results["blank_join"] = [x for x, _ in g.edges["blank0"] if x in starts]
        results["identity"] = range(len(g.terms))
    expected = {key: [g.terms[v] for v in ids] for key, ids in results.items()}
    orders = set(stats)
    need(cases.keys() == expected.keys(), "query roster")
    for name, case in cases.items():
        need(case["order"] is (name in orders) and wire(stats.get(name)) == wire(case["stats"]),
             "order contract or candidate statistics")
        need(score(name, case["expected"], expected, orders)["registered"], "generator answer mismatch")
        need(("ORDER BY" in case["query"]) == (name == "ordered")
             and (" LIMIT 2 OFFSET 1" in case["query"]) == (name in SLICES), "order/slice syntax")
    return expected, orders, certs


def generate(profile):
    need(file_hash(HERE/"suite.py") == SUITE, "generator drift")
    sys.path.insert(0, str(HERE))
    import suite
    need(Path(suite.__file__).resolve() == HERE/"suite.py", "wrong generator")
    data, cases = suite.prepare(profile["scale"], profile["pressure"], profile["boundary_depth"])
    validate(profile, data, cases)
    return data, cases


def validate(profile, data, cases):
    need(digest(data) == profile["graph_sha256"] and data.count(b"\n") == profile["triples"]
         and digest(wire(cases)) == profile["cases_sha256"] and len(cases) == profile["cases"],
         "wrong graph or bundle")
