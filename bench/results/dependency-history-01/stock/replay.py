"""Replay stock path work from the public event seed and a compact decision witness."""
from collections import defaultdict, deque
import csv
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
GENERATOR = HERE.parent / "generator"
APIS = ("ids", "http")
FAMILIES = ("review", "alternate", "monitor", "all")
DIGESTS = {
    "graph.nt": "74ef9fb24b2c61b4f2adafacc20a11faea349dfefc4b233809db2419e3bd50cf",
    "roster.tsv": "67f840d5753247bc3800eb7e32e29eb049f65041ef6cc99c39040b5e8c7974a1",
    "truth.tsv": "21a6800c5280326df1a087089c5cad2ba35fc33552c166c6eaf615692ce7baea",
}
TYPED = "75413c70e95fe13bae2b03199ff7cb3c798c08ab54a3e388154e4c0c6ce0d7b6"
COUNTERS = "7e6f1ee4d367c81cf3291f4002eb9c5e104e504ac6cfa8e603e07521cc51020b"
ROUTES = "04ab9f4b8bbef1158104ead466f42e5350135aa4d1779e97857d8ed010327a67"
FIELDS = "n budget result_rows roots calls reused csr returned visits adjacent total_visits total_edges".split()
HEADER = ["key", "api", "step", *FIELDS]
WITNESS = ["key", "decisions", "ordered_sha256"]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def fingerprint(rows):
    return digest(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("ascii"))


def table(header, rows):
    lines = ["\t".join(header)]
    lines.extend("\t".join(map(str, row)) for row in rows)
    return ("\n".join(lines) + "\n").encode("ascii")


def closure(edges, source):
    """Use positive-length reachability, expanding the source once even on a cycle."""
    pending = deque([source])
    expanded = {source}
    endpoints = set()
    work = 0
    while pending:
        root = pending.popleft()
        adjacent = edges.get(root, ())
        work += len(adjacent)
        for target in adjacent:
            endpoints.add(target)
            if target not in expanded:
                expanded.add(target)
                pending.append(target)
    return endpoints, len(expanded), work


@dataclass(frozen=True)
class Demand:
    source: str
    target: str
    count: int
    visits: int
    edges: int


@dataclass
class Query:
    predicate: str
    inverse: bool
    demands: list
    answers: list


def binding(case, pos, x, y, values):
    def uri(text):
        return dict(type="uri", value=text)
    slot = (dict(type="literal", datatype="http://www.w3.org/2001/XMLSchema#integer", value=str(pos))
            if values else uri(f"urn:tl:slot:{case}:{pos:04d}"))
    return dict(slot=slot, x=uri(x[1:-1]), y=uri(y[1:-1]))


def workload():
    sys.path.insert(0, str(GENERATOR))
    import kit
    data = kit.numeric()
    for name, pin in DIGESTS.items():
        require(digest(data[name]) == pin, "changed input " + name)
    edges = defaultdict(lambda: defaultdict(set))
    for line in data["graph.nt"].decode("ascii").splitlines():
        x, predicate, y, dot = line.split()
        forward = edges[predicate, False][x]
        require(dot == "." and y not in forward, "malformed or duplicate dependency")
        forward.add(y)
        edges[predicate, True][y].add(x)

    def read(name):
        return csv.DictReader(data[name].decode("ascii").splitlines(), delimiter="\t")

    cases = defaultdict(list)
    for demand, truth in zip(read("roster.tsv"), read("truth.tsv"), strict=True):
        case = demand["case"]
        require(case == truth["case"] and demand["pos"] == truth["pos"] == str(len(cases[case])),
                "demand position")
        x, y = (f"<urn:tl:node:{demand[k]}>" for k in "xy")
        cases[case].append((x, y, "<urn:tl:predicate:" + demand["predicate"] + ">", truth["value"]))
    require(len(cases) == 79 and sum(map(len, cases.values())) == 2685, "demand coverage")

    queries = {}
    for case, pairs in cases.items():
        predicate, = {item[2] for item in pairs}
        for inv, forms in ((False, "vtu"), (True, "wiz")):
            roots = {}
            demands, true_pairs = [], []
            for pos, (x, y, _, truth) in enumerate(pairs):
                source, target = (y, x) if inv else (x, y)
                if source not in roots:
                    roots[source] = closure(edges[predicate, inv], source)
                endpoints, visits, count = roots[source]
                hit = target in endpoints
                require(str(int(hit)) == truth, "closure disagreement")
                if hit:
                    true_pairs.append((pos, x, y))
                demands.append(Demand(source, target, len(endpoints), visits, count))
            for form in forms:
                answers = [binding(case, i, x, y, form in "vw") for i, x, y in true_pairs]
                queries[form + "-" + case] = Query(predicate, inv, demands, answers)
    ordered = dict(sorted(queries.items()))
    inventory = "".join(f"{k}\t{len(q.answers)}\t{fingerprint(q.answers)}\n" for k,q in ordered.items())
    require(digest(inventory.encode("ascii")) == TYPED, "ordered typed reference drift")
    return ordered


def metrics(query, decisions):
    """The observed branch sequence is evidence. Derive work independently of the ledger."""
    keys, roots = set(), set()
    calls = csr = returned = visits = adjacent = all_visits = all_edges = 0
    require(len(decisions) == len(query.demands), "branch count")
    for demand, branch in zip(query.demands, decisions, strict=True):
        pair = demand.source, demand.target
        if pair in keys:
            require(branch == ".", "unexpected duplicate expansion")
            continue
        require(branch in ("s", "c"), "missing expansion or unknown branch")
        keys.add(pair)
        roots.add(demand.source)
        calls += 1
        returned += demand.count
        all_visits += demand.visits
        all_edges += demand.edges
        if branch == "c":
            csr += 1
        else:
            visits += demand.visits
            adjacent += demand.edges
    n = len(decisions)
    return (n, 0, len(query.answers), len(roots), calls, n-calls, csr, returned,
            visits, adjacent, all_visits, all_edges)


def replay(queries, route_bytes, counter_bytes):
    rows = csv.reader(route_bytes.decode("ascii").splitlines(), delimiter="\t")
    require(next(rows) == WITNESS, "route header")
    computed = {}
    for item, (key, q) in zip(rows, queries.items(), strict=True):
        label, decisions, typed = item
        require(label == key and typed == fingerprint(q.answers), "order or typed commitment")
        computed[key] = metrics(q, decisions)
    stream = ((key, api, step, *values) for api in APIS for step in (0, 1)
              for key, values in computed.items())
    require(table(HEADER, stream) == counter_bytes, "counter mismatch or changed order")
    return computed


def summary(computed):
    # Report one form, one pass and one API per direction. Never multiply evidence by repeats.
    cols = [k for k in FIELDS if k != "budget"]
    rows = []
    for family in FAMILIES:
        for forms in ("vtu", "wiz"):
            values = []
            for key, row in computed.items():
                if key[0] != forms[0] or (family != "all" and key.split("-")[1] != family):
                    continue
                require(all(computed[f + key[1:]] == row for f in forms), "within-orientation counters differ")
                values.append(dict(zip(FIELDS, row, strict=True)))
            rows.append([family, forms, len(values), *(sum(row[k] for row in values) for k in cols)])
    return table(["family", "forms", "queries", *cols], rows)


def main():
    routes = (HERE/"routes.tsv").read_bytes()
    counters = (HERE/"counters.tsv").read_bytes()
    require(digest(routes) == ROUTES and digest(counters) == COUNTERS, "ledger digest")
    queries = workload()
    computed = replay(queries, routes, counters)
    require(len(computed) == 474 and summary(computed) == (HERE/"summary.tsv").read_bytes(), "summary")
    print("Verified 474 requests x 2 APIs x 2 passes = 1,896 stock counter rows.")
    for field in ("returned", "roots", "total_edges"):
        i = FIELDS.index(field)
        paired = [(key[2:], values[i], computed["w" + key[1:]][i])
                  for key, values in computed.items() if key.startswith("v-")]
        losses = [(name, a, b) for name, a, b in paired if b > a]
        lower = sum(b < a for _, a, b in paired)
        equal = len(paired) - len(losses) - lower
        print(f"{field} inverse lower/equal/higher {lower}/{equal}/{len(losses)}")
        if losses:
            print("Largest increase", max(losses, key=lambda v: v[2] - v[1]))


if __name__ == "__main__":
    main()
