"""Frozen BI SELECT replies and generator-side proof of the Q3 cutoff."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

ROOT = Path(__file__).resolve().parent
Q1, Q3, Q4 = "bi_q1_factorized_tree", "bi_q3_shared_ranges", "bi_q4_expr_not_exists"
KEYS = (Q1, Q3, Q4)
ORDER = {Q1: ("reviewCount", "productType"), Q3: ("ratio", "product"), Q4: ("avgPrice", "feature")}
XSD = "http://www.w3.org/2001/XMLSchema#"
DATA = json.loads((ROOT / "fixtures.json").read_bytes())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def decode(raw):
    data = json.loads(raw, object_pairs_hook=unique)
    names = data["head"]["vars"]
    rows = data["results"]["bindings"]
    require(isinstance(names, list) and all(isinstance(x, str) for x in names)
            and len(set(names)) == len(names), "bad variables")
    require(isinstance(rows, list), "bad bindings")
    for row in rows:
        require(isinstance(row, dict) and row.keys() <= set(names), "unknown binding")
        for term in row.values():
            require(isinstance(term, dict) and isinstance(term.get("value"), str)
                    and term.get("type") in ("literal", "uri", "bnode", "typed-literal")
                    and term.keys() <= {"value", "type", "datatype", "xml:lang"}
                    and all(isinstance(v, str) for v in term.values()), "bad RDF term")
    return sorted(names), rows


def signature(names, bindings, ordered=True):
    # bench/vldb/run_queries.py canonical(). Missing cells and multiplicity survive.
    rows = [json.dumps([r.get(k) for k in names], sort_keys=True, separators=(",", ":")).encode()
            for r in bindings]
    if not ordered:
        rows.sort()
    h = sha256(json.dumps(names).encode())
    for row in rows:
        h.update(b"\n" + row)
    return h.hexdigest()


def inspect(raw):
    names, rows = decode(raw)
    return dict(rows=len(rows), wire_sha256=sha256(raw).hexdigest(),
                typed_sha256=signature(names, rows), bag_sha256=signature(names, rows, False))


def compare(actual, reference):
    if actual["typed_sha256"] == reference["typed_sha256"] and actual["rows"] == reference["rows"]:
        return "exact"
    return "order" if actual["bag_sha256"] == reference["bag_sha256"] else "terms_or_multiplicity"


def query(key):
    return ROOT / "queries" / (key + ".rq")


def jena(suite, key):
    return (ROOT / "jena" / suite / (key + ".json")).read_bytes()


def lexical_products(n):
    """Traverse decimal prefixes in IRI order, without sorting the full graph."""
    def walk(p):
        if p < n:
            yield p
            for d in range(10):
                yield from walk(10 * p + d)
    yield 0
    for p in range(1, 10):
        yield from walk(p)


WINDOWS = {Q3: (4, 6, 2, 4), "overlap": (4, 8, 2, 6), "split": (1, 2, 2, 3)}


def q3_oracle(scale, key=Q3):
    # workload.py gen_bsbm emits r = p + round * n. Scores repeat every 12 products.
    n = 80_000 * scale
    lo, hi, prev, end = WINDOWS[key]
    scores = {}
    counts = Counter()
    for p in range(12):
        months = Counter(1 + (p + (n + 5) * t) % 12 for t in range(20))
        a = sum(months[t] for t in range(lo, hi))
        b = sum(months[t] for t in range(prev, end))
        if a and b:
            scores[p] = struct.unpack(">f", struct.pack(">f", a / b))[0]
            counts[scores[p]] += (n - 1 - p) // 12 + 1
    if not counts:
        require(scale == 11 and key == "split", "unexpected empty Q3")
        return dict(typed_sha256=signature(["product", "ratio"], []), eligible=0, rows=0,
                    primary_tie_count=0, unresolved_full_key_ties=False, bindings=[])
    peak = max(counts)
    require(counts[peak] > 10 and peak in (1.0, 1.5, 2.0), "unexpected Q3 tie class")
    winners = []
    for p in lexical_products(n):
        if scores.get(p % 12) == peak:
            winners.append(f"http://bsbm.org/Product{p}")
            if len(winners) == 11:
                break
    bindings = [{"product": {"type": "uri", "value": iri},
                 "ratio": {"type": "literal", "value": str(peak), "datatype": XSD + "float"}}
                for iri in winners[:10]]
    return dict(typed_sha256=signature(["product", "ratio"], bindings),
                eligible=sum(counts.values()), rows=len(bindings), bindings=bindings, primary_tie_count=counts[peak], ratio=str(peak),
                tenth=winners[9], eleventh=winners[10], unresolved_full_key_ties=False)


def references(suite):
    spec = DATA[suite]
    require(set(spec["refs"]) == set(KEYS), "missing query")
    result = {}
    for key in KEYS:
        record = spec["refs"][key]
        raw = jena(suite, key)
        obs = inspect(raw)
        require(all(obs[k] == record[k] for k in ("rows", "typed_sha256", "wire_sha256")),
                f"{suite} {key} Jena identity")
        require(sha256(query(key).read_bytes()).hexdigest() == record["query_sha256"],
                f"{key} query identity")
        score, iri = ORDER[key]
        names, bindings = decode(raw)
        require(names == sorted([score, iri]) and len(bindings) == 10, "unexpected projection")
        rank = [(-float(r[score]["value"]), r[iri]["value"]) for r in bindings]
        require(rank == sorted(rank) and len({i for _, i in rank}) == 10
                and all(r[iri]["type"] == "uri" for r in bindings), "ambiguous Jena order")
        obs["returned_primary_ties"] = 10 - len(set(v for v, _ in rank))
        result[key] = obs
    proof = q3_oracle(spec["scale"])
    require(proof["typed_sha256"] == result[Q3]["typed_sha256"], "generator/Jena Q3 disagreement")
    for key, windows in WINDOWS.items():
        months = iter(windows)
        expected = re.sub(r"2026-\d\d-01", lambda _: f"2026-{next(months):02d}-01", query(Q3).read_text())
        require(query(key).read_text() == expected, "control query drift")
        if key != Q3:
            control = q3_oracle(spec["scale"], key)
            names = ["product", "ratio"]
            result[key] = dict(rows=control["rows"], typed_sha256=control["typed_sha256"],
                               bag_sha256=signature(names, control["bindings"], False))
    return result


if __name__ == "__main__":
    for name, spec in DATA.items():
        refs = references(name)
        for key in WINDOWS:
            proof = q3_oracle(spec["scale"], key)
            del proof["bindings"]
            print(name, key, json.dumps(proof, sort_keys=True))
        print("Duplicate primary scores in the ten Jena rows", {k: v["returned_primary_ties"] for k, v in refs.items() if k in KEYS})
