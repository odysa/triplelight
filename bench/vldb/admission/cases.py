"""Fixed subject order, independent predicate pairs and an RDF-set bag oracle."""
import itertools
import json
from decimal import Decimal, localcontext

XSD = "http://www.w3.org/2001/XMLSchema#"
CASES = ("dense", "density81", "density79", "far", "extra", "mixed", "patchy")
HOT = ("hot0", "hot1", "hot2")
BURST = tuple(f"burst{i}" for i in range(8))


def generate(path, n, pressure=False):
    # Dense covers every subject. Fixed-width subject IRIs sort contiguously
    # outside the predicate and literal ranges in the external builder.
    end = n - n // 12
    with path.open("w", encoding="ascii", newline="\n", buffering=1 << 20) as out:
        for index, case in enumerate(HOT + BURST if pressure else CASES):
            # Keep the ordinary cases comparable, vary answers across hot pairs.
            salt = index if pressure else 0
            density = {"density81": 81, "density79": 79}.get(case, 100)
            for i in range(n):
                subject = f"<urn:s:{i:012d}>"
                key = (i * 13 + i // 101 + 5 * salt) % 64
                if i >= n // 16:
                    out.write(f'{subject} <urn:{case}:k> "{key}"^^<{XSD}integer> .\n')
                    if case == "mixed" and (i % 37 == 0 or i == n // 2):
                        out.write(f'{subject} <urn:{case}:k> "{(key + 1) % 64}"^^<{XSD}integer> .\n')
                if case == "far":
                    if n // 2 <= i < n - 1:
                        continue
                elif i >= end:
                    continue
                if i != end - 1 and i * 37 % 100 >= density:
                    continue
                if case == "patchy" and (15 * i // end) % 2:
                    continue
                value = (i * 7 + i // 17 + 3 * salt) % 13 - 6
                out.write(f'{subject} <urn:{case}:v> "{value}"^^<{XSD}integer> .\n')
                if (case == "extra" and i == end - 1) or (case == "mixed" and (i % 29 == 0 or i == n // 2)):
                    out.write(f'{subject} <urn:{case}:v> "{value + 1}"^^<{XSD}integer> .\n')
                if case == "mixed" and i == n // 2:
                    out.write(f'{subject} <urn:{case}:v> "{value - 1}"^^<{XSD}integer> .\n')


def literal(value, datatype="integer"):
    return dict(type="literal", value=str(value), datatype=XSD + datatype)


def binding(key, count, total):
    # |value| <= 7, so rounding the rational to 28 places always fits
    # TripleLight's decimal mantissa. Compare the typed lexical form too.
    with localcontext() as ctx:
        ctx.prec = 60
        avg = format(Decimal(total) / count, ".28f").rstrip("0")
    return dict(k=literal(key), n=literal(count), total=literal(total),
                avg=literal(avg + "0" if avg.endswith(".") else avg, "decimal"))


def oracle(path):
    """Read the generated N-Triples subset. Keep just one subject's edges in memory."""
    groups, domains = {}, {}
    with path.open(encoding="ascii") as src:
        for subject, lines in itertools.groupby(src, lambda line: line.split(" ", 1)[0]):
            i = int(subject[7:-1])
            edges = {"k": set(), "v": set()}
            for line in lines:
                _, pred, obj, _ = line.split()
                case, side = pred[5:-1].split(":")
                edges[side].add(int(obj.split('"')[1]))
            pair = domains.setdefault(case, {})
            totals = groups.setdefault(case, {})
            for side, terms in edges.items():
                if terms:
                    d = pair.setdefault(side, dict(first=i, subjects=0, rows=0, multi=0))
                    d["last"] = i
                    d["subjects"] += 1
                    d["rows"] += len(terms)
                    d["multi"] += len(terms) > 1
            # Deduplicate triples before the join, then count every binding.
            for key, value in itertools.product(edges["k"], edges["v"]):
                state = totals.setdefault(key, [0, 0])
                state[0] += 1
                state[1] += value
    for pair in domains.values():
        for d in pair.values():
            d["density"] = d["subjects"] / (d["last"] - d["first"] + 1)
    return groups, domains


def phases(requests, pressure, shift=False):
    """Phase name, predicate pair, distinct query parameter indices."""
    if shift:
        for case in HOT[:2]:
            yield case, case, range(requests)
        for case in (HOT[2], BURST[0]):
            yield f"shift_{case}", case, range(2 * requests)
        return
    for case in HOT if pressure else CASES:
        yield case, case, range(requests)
    later = range(requests, requests * 2)
    if pressure:
        for i, case in enumerate(BURST):
            yield case, case, range(1 + i % 2)
        for case in HOT:
            yield f"revisit_{case}", case, later
    else:
        yield "revisit", "dense", later


def workload(groups, requests, canonical, pressure=False, shift=False):
    for phase, case, parameters in phases(requests, pressure, shift):
        bindings = {k: binding(k, *state) for k, state in groups[case].items()}
        for step, param in enumerate(parameters, 1):
            excluded = (17 * param) % 64
            query = (f"SELECT ?k (COUNT(*) AS ?n) (SUM(?v) AS ?total) (AVG(?v) AS ?avg) "
                     f"WHERE {{ ?s <urn:{case}:k> ?k . ?s <urn:{case}:v> ?v }} "
                     f"GROUP BY ?k HAVING (?k != {excluded})")
            rows = [row for k, row in bindings.items() if k != excluded]
            body = dict(head={"vars": ["k", "n", "total", "avg"]}, results={"bindings": rows})
            yield dict(phase=phase, step=step, query=query,
                       expected=canonical(json.dumps(body), ordered=False))
