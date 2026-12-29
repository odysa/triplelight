#!/usr/bin/env python3
"""Generate, verify or grade a finite SPARQL SELECT qualification panel offline."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

NS = "http://example.org/lane/"
XSD = "http://www.w3.org/2001/XMLSchema#"
LIMIT = 1 << 20  # Bound one result document. The largest oracle is under 8 KiB.
N = 65544
LAST = 16384
HOLES = (254, 255, 500, 8190, 8192, 8194, 16380)
RUNS = {256: 513, 257: 8, 4095: 8205, 16382: 4097, 16384: 4103}
FOCUS = "ABCDE"
EIGHT = "E B missing A orphan D C A"
INTEGER = f'"7"^^<{XSD}integer>'
BOOLEAN = f'"true"^^<{XSD}boolean>'
SMALL_OBJECTS = (
    ("q000", "A"), ("q000", "B"), ("q000", "C"),
    *((f"q{i:03}", "ABCDE"[i % 5]) for i in range(1, 18)),
    ("q018", "R"), ("q019", "q019"), ("q020", f'"{NS}A"'),
    ("q021", INTEGER), ("q022", '"A"@en'), ("q023", BOOLEAN),
    ("q024", "orphan"),
    *((f"q{i:03}", "noise") for i in range(25, 158)),
)


def subj(i):
    return f"s{i:05}"


def value(i):
    return f"v{i:05}"


def nt(s, p, o):
    term = o if o.startswith('"') else f"<{NS}{o}>"
    return f"<{NS}{s}> <{NS}{p}> {term} .\n".encode("ascii")


def triples():
    # Open P first, then introduce the s-domain before the v-domain.
    yield nt(subj(0), "P", value(0))
    for s in range(N):
        tag = "noise"
        if s < 16380 and s % 2 == 0:
            tag = "A" if s % 4 == 0 else "D"
        elif s == 16380:
            tag = "B"
        elif s == 16382:
            tag = "C"
        elif s == LAST:
            tag = "E"
        elif s == N - 1:
            tag = "Z"
        yield nt(subj(s), "kind", tag)
        if s == 16382:
            yield nt(subj(s), "kind", "R")
    rank = 1
    for s in range(1, LAST + 1):
        if s not in HOLES:
            for _ in range(RUNS.get(s, 1)):
                yield nt(subj(s), "P", value(rank))
                rank += 1
    for s, t in SMALL_OBJECTS:
        yield nt(s, "small", t)


def iri(local):
    return {"type": "uri", "value": NS + local}


def literal(text, datatype):
    return {"type": "literal", "datatype": XSD + datatype, "value": str(text)}


def answer(names, rows):
    def term(obj):
        if isinstance(obj, dict):
            return obj
        return literal(obj, "integer") if isinstance(obj, int) else iri(obj)

    fields = names.split()
    bindings = [{v: term(obj) for v, obj in zip(fields, row, strict=True)
                 if obj is not None} for row in rows]
    if len(bindings) > 128:
        raise ValueError("answer is not compact")
    return {"head": {"vars": fields}, "results": {"bindings": bindings}}


def panel():
    cases = {}

    def add(case, purpose, body, names, rows, **metadata):
        query = f"PREFIX x: <{NS}> {body}\n"
        if case in cases or len(query.splitlines()) != 1:
            raise ValueError(case)
        cases[case] = (query, answer(names, rows), {"purpose": purpose, **metadata})

    small_panel(add)
    join_panel(add)
    return cases


def choices(tokens):
    return ", ".join("x:" + item for item in tokens.split())


def small_panel(add):
    def pairs(tags):
        return [(s, t) for s, t in SMALL_OBJECTS if t in tags.split()]

    def positive(case, tags, purpose, tail="", pick=slice(None)):
        query = ("SELECT ?s ?t WHERE { ?s x:small ?t . FILTER (?t IN ("
                 + choices(tags) + ")) } ORDER BY ?s ?t" + tail)
        matched = pairs(tags)
        add(case, purpose, query, "s t", matched[pick], seed_rows=len(matched),
            raw_width=len(tags.split()))

    positive("in_one", "A", "One IRI. The literal spelling of its full IRI does not match.")
    positive("in_interleave", "C A B", "One subject in three distinct postings.")
    positive("in_eight", EIGHT.replace("orphan", "s00000"),
             "Eight raw constants, one duplicate, one absent ID, one known empty lane. Exact 20/160.")
    positive("in_nine", EIGHT.replace("orphan", "s00000") + " C",
             "Same set as in_eight, nine raw constants before deduplication.")
    positive("in_broad", "A B C D E R", "One over the one-eighth guard at 21/160.")
    positive("in_empty", "missing nowhere", "All constants absent from the graph.")
    positive("in_known_empty", "s00000 missing", "Globally present IRI, zero rows for this predicate.")
    positive("in_slice", "A B C", "Slice through interleaved postings.", " LIMIT 6 OFFSET 2", slice(2, 8))
    positive("in_limit_zero", "A B C", "Zero-size ordered slice.", " LIMIT 0", slice(0, 0))
    add("in_project_bag", "Repeated list constants do not multiply. Projecting away the object does.",
        "SELECT ?s WHERE { ?s x:small ?t . FILTER (?t IN (x:B, x:A, x:C, x:A)) } ORDER BY ?s",
        "s", [(s,) for s, _ in pairs("A B C")])
    add("in_same_slot", "A self-loop, with identical subject and object variable.",
        "SELECT ?s WHERE { ?s x:small ?s . FILTER (?s IN (x:A, x:q019)) } ORDER BY ?s",
        "s", [("q019",)])
    add("in_subject", "Membership on the subject. Output three different RDF literal kinds.",
        "SELECT ?s ?t WHERE { ?s x:small ?t . FILTER (?s IN (x:q021, x:q022, x:q023)) } ORDER BY ?s ?t",
        "s t", [("q021", literal(7, "integer")),
                ("q022", {"type": "literal", "xml:lang": "en", "value": "A"}),
                ("q023", literal("true", "boolean"))])
    add("in_mixed", "IRI and literal constants, including a string spelling the IRI.",
        f'SELECT ?s WHERE {{ ?s x:small ?t . FILTER (?t IN (x:A, 7, "{NS}A")) }} ORDER BY ?s',
        "s", [(s,) for s, _ in pairs("A")] + [("q020",), ("q021",)])
    add("in_not", "Negated membership does not become positive membership. Only IRI objects in scope.",
        "SELECT ?s ?t WHERE { VALUES ?s { x:q000 x:q001 x:q002 x:q003 } ?s x:small ?t . "
        "FILTER (?t NOT IN (x:A, x:B, x:missing)) } ORDER BY ?s ?t",
        "s t", [("q000", "C"), ("q002", "C"), ("q003", "D")])
    add("in_extra_filter", "Conjunct removes a matching subject across multiple postings.",
        "SELECT ?s ?t WHERE { ?s x:small ?t . FILTER (?t IN (x:A, x:B) && ?s != x:q000) } ORDER BY ?s ?t",
        "s t", [(s, t) for s, t in pairs("A B") if s != "q000"])
    add("in_bound_values", "Repeated bound rows multiply each solution. UNDEF can still join.",
        "SELECT ?s ?t WHERE { VALUES (?s ?t) { (x:q000 UNDEF) (x:q000 x:B) (x:q000 x:B) "
        "(x:q001 x:A) (x:q003 UNDEF) } ?s x:small ?t . FILTER (?t IN (x:B, x:A)) } ORDER BY ?s ?t",
        "s t", [("q000", "A")] + [("q000", "B")] * 3)
    add("in_optional", "Left join keeps unbound solutions after a local filter fails.",
        "SELECT ?s ?t WHERE { VALUES ?s { x:q000 x:q002 x:missing } OPTIONAL { "
        "?s x:small ?t . FILTER (?t IN (x:A, x:B)) } } ORDER BY ?s ?t",
        "s t", [("missing", None), ("q000", "A"), ("q000", "B"), ("q002", None)])
    add("in_unbound", "An outer filter drops both the unbound and nonmatching cases.",
        "SELECT ?s ?t WHERE { VALUES ?s { x:q000 x:q002 x:missing } OPTIONAL { "
        "?s x:small ?t . } FILTER (?t IN (x:A, x:B)) } ORDER BY ?s ?t",
        "s t", [("q000", "A"), ("q000", "B")])
    add("in_scratch", "Two equal computed IRIs have no stored ID. Keep both.",
        "SELECT ?t WHERE { VALUES ?s { x:nowhere x:nowhere x:A } "
        "BIND (IRI(STR(?s)) AS ?t) FILTER (?t IN (x:nowhere, x:A)) } ORDER BY ?t",
        "t", [("A",), ("nowhere",), ("nowhere",)])
    add("in_graph", "A named graph is absent. A default-graph hit must not leak.",
        "SELECT ?s ?t WHERE { GRAPH x:A { ?s x:small ?t . "
        "FILTER (?t IN (x:A, x:B)) } } ORDER BY ?s ?t", "s t", [])
    add("in_sum", "Non-COUNT aggregation above the filtered scan.",
        "SELECT ?t (SUM(1) AS ?n) WHERE { ?s x:small ?t . "
        "FILTER (?t IN (x:C, x:A, x:B)) } GROUP BY ?t ORDER BY ?t",
        "t n", [(t, len(pairs(t))) for t in "ABC"])
    add("in_predicate", "Variable predicate with a bound subject and two matching objects.",
        "SELECT ?p ?t WHERE { x:q000 ?p ?t . FILTER (?t IN (x:C, x:A)) } ORDER BY ?p ?t",
        "p t", [("small", "A"), ("small", "C")])



# Closed forms over strided populations. No triple scan supplies join answers.
def population(tag):
    if tag == "A":
        return range(0, 16380, 4)
    if tag == "D":
        return range(2, 16380, 4)
    if tag == "noise":
        return (*range(1, 16384, 2), *range(16385, N - 1))
    return {"B": (16380,), "C": (16382,), "E": (16384,),
            "R": (16382,), "Z": (65543,)}.get(tag, ())


def degree(s):
    return RUNS.get(s, 1) if 0 <= s <= LAST and s not in HOLES else 0


def start(s):
    """First zero-based object rank under s, or its insertion position."""
    return min(s, LAST + 1) - sum(h < s for h in HOLES) + sum(
        n - 1 for k, n in RUNS.items() if k < s
    )


def join_panel(add):
    def owners(tags):
        return Counter(s for t in sorted(set(tags.split())) for s in population(t))

    def counts(mult):
        distinct = sum(degree(s) for s in mult)
        total = sum(degree(s) * n for s, n in mult.items())
        subjects = sum(degree(s) != 0 for s in mult)
        return total, subjects, distinct

    def source(tags, keep=False):
        if tags == "noise":
            inner = "?s x:kind x:noise ."
        else:
            inner = "?s x:kind ?t . FILTER (?t IN (" + choices(tags) + "))"
        projection = "?s ?t" if keep else "?s"
        return "{ SELECT " + projection + " WHERE { " + inner + " } } ?s x:P ?v ."

    def describe(tags, mult):
        return {
            "join": {
                "choices": tags.split(),
                "driver": "constant" if tags == "noise" else "in",
                "seed_rows": mult.total(),
                "distinct_keys": len(mult),
                "matches": counts(mult)[0],
            }
        }

    def counted(name, tags, purpose, keep=False):
        mult = owners(tags)
        prefix = "SELECT ?t " if keep else "SELECT "
        query = (prefix + "(COUNT(?v) AS ?matches) (COUNT(DISTINCT ?s) AS ?subjects) "
                 "(COUNT(DISTINCT ?v) AS ?objects) WHERE { " + source(tags, keep) + " }")
        cols = "matches subjects objects"
        if keep:
            query += " GROUP BY ?t ORDER BY ?t"
            cols = "t " + cols
            rows = [(t, *counts(owners(t))) for t in sorted(set(tags.split()))
                    if counts(owners(t))[0]]
        else:
            rows = [counts(mult)]
        add(name, purpose, query, cols, rows, **describe(tags, mult))

    counted("merge_4095", "A", "One below the merge threshold.")
    counted("merge_4096", "A B", "Exactly at threshold. Highest requested key has no object.")
    counted("merge_4097", "C A B", "Hot high key after a gap, followed by unrequested payload.")
    counted("merge_8192", "D B A C", "Exactly one driver morsel ending inside a long subject run.")
    counted("merge_8193", EIGHT, "Second morsel owns the final hot key at the predicate boundary.")
    counted("merge_nine", EIGHT + " C", "Same driver set, raw IN width nine.")
    counted("merge_missing_tail", "A B C D Z", "Second morsel starts beyond all payload subjects.")
    counted("merge_duplicate", "D A B R C", "Duplicate key spans the 8192 split. Multiply every object twice.")
    counted("merge_broad", "A B C D E R", "One over the IN seed cap, plus a duplicate driver.")
    counted("merge_group", "D A C E B", "Retain a tag through the cursor and count each contributing group.", True)
    counted("merge_group_dup", "D A C E R", "Same hot subject contributes to two different groups.", True)
    counted("merge_constant", "noise", "No IN. Odd keys include a long run, then seven empty morsels.")

    # Object labels identify exact edge ranks, including rows which must be absent.
    probes = {
        0: (0,), 1: (0,), 252: (0,), 253: (0,), 256: (0, 1, 2, 511, 512),
        257: (0, 7), 258: (0,), 260: (0,), 498: (0,), 501: (0,), 502: (0,),
        4094: (0,), 4095: (0, 4095, 4096, 8204), 4096: (0,),
        8188: (0,), 8191: (0,), 8195: (0,), 8196: (0,),
        16378: (0,), 16381: (0,), 16382: (0, 1, 4094, 4095, 4096),
        16383: (0,), 16384: (0, 1, 4095, 4096, 4101, 4102),
    }
    # Also straddle absolute 4096 and 8192 boundaries in the predicate stream.
    ranks = {start(s) + i for s, offsets in probes.items() for i in offsets}
    ranks.update(i + delta for i in range(4096, start(LAST + 1), 4096)
                 for delta in (-1, 0, 1))
    for name, tags, purpose in [
        ("merge_edges", EIGHT, "Check exact pairs and forbidden neighbors across gaps, runs and both ends."),
        ("merge_edges_dup", "A D R C B", "Check both copies of every sampled edge of the duplicated high key."),
    ]:
        mult = owners(tags)
        filter_list = choices(" ".join(value(i) for i in sorted(ranks)))
        query = ("SELECT ?s ?v WHERE { { SELECT ?s ?v WHERE { " + source(tags) +
                 " } } FILTER (?v IN (" + filter_list + ")) } ORDER BY ?s ?v")
        rows = []
        for s, copies in sorted(mult.items()):
            first = start(s)
            for i in range(first, first + degree(s)):
                if i in ranks:
                    rows.extend([(subj(s), value(i))] * copies)
        add(name, purpose, query, "s v", rows, probed_ranks=sorted(ranks), **describe(tags, mult))

    # The final true row of s16382 lies immediately before the first true row of s16384.
    mult = owners(EIGHT)
    offset = counts(mult)[0] - degree(16384) - 2
    rows = [(subj(16382), value(start(16382) + j)) for j in (4095, 4096)]
    rows.extend((subj(16384), value(start(16384) + j)) for j in range(3))
    query = ("SELECT ?s ?v WHERE { " + source(EIGHT) + " } ORDER BY ?s ?v "
             f"LIMIT 5 OFFSET {offset}")
    add("merge_slice", "Ordered offset crosses the 8192 driver cut. Every projected pair is unique.",
        query, "s v", rows, **describe(EIGHT, mult))



def encoded(obj):
    return (json.dumps(obj, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode("ascii")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def graph_info(stream=None):
    digest = hashlib.sha256()
    rows = size = 0
    for line in triples():
        if stream is not None:
            stream.write(line)
        digest.update(line)
        rows += 1
        size += len(line)
    return {"path": "graph.nt", "sha256": digest.hexdigest(), "triples": rows, "bytes": size}


def fixture(root, create):
    graph = root / "graph.nt"
    if create:
        root.mkdir()
        (root / "queries").mkdir()
        (root / "expected").mkdir()
        with graph.open("xb") as stream:
            info = graph_info(stream)
    else:
        info = graph_info()
        if graph.stat().st_size != info["bytes"] or file_sha(graph) != info["sha256"]:
            raise ValueError("graph.nt differs from the registered fixture")

    hashes = {"graph.nt": info["sha256"]}

    def bind(name, data):
        path = root / name
        if create:
            with path.open("xb") as stream:
                stream.write(data)
        elif path.stat().st_size != len(data) or file_sha(path) != sha(data):
            raise ValueError(name + " differs from the registered fixture")
        hashes[name] = sha(data)
        return hashes[name]

    cases = panel()
    manifest = {"version": 1, "graph": info, "cases": []}
    for name, (query, expected, metadata) in cases.items():
        qpath, apath = f"queries/{name}.rq", f"expected/{name}.json"
        manifest["cases"].append(dict(
            case=name, query=qpath, expected=apath,
            query_sha256=bind(qpath, query.encode("ascii")),
            answer_sha256=bind(apath, encoded(expected)),
            rows=len(expected["results"]["bindings"]), **metadata,
        ))
    bind("manifest.json", encoded(manifest))
    sums = "".join(f"{digest}  {name}\n" for name, digest in sorted(hashes.items()))
    bind("SHA256SUMS", sums.encode("ascii"))
    if not create:
        extras = sorted(str(p.relative_to(root)) for p in root.rglob("*")
                        if p.is_file() and str(p.relative_to(root)) not in hashes)
        if extras:
            raise ValueError(f"unregistered files in fixture: {extras!r}")
    return cases, {"graph": info, "cases": len(cases), "sums_sha256": hashes["SHA256SUMS"]}


def unique(entries):
    result = {}
    for k, v in entries:
        if k in result:
            raise ValueError(f"duplicate JSON key {k!r}")
        result[k] = v
    return result


def expect(ok, reason):
    if not ok:
        raise ValueError(reason)


def binding_key(binding):
    return json.dumps(binding, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def validate(document):
    expect(type(document) is dict and set(document) == {"head", "results"}, "expected SELECT results")
    head = document["head"]
    expect(type(head) is dict and set(head) == {"vars"}, "expected head.vars only")
    names = head["vars"]
    expect(type(names) is list and all(type(v) is str for v in names)
           and len(names) == len(set(names)), "invalid head.vars")
    results = document["results"]
    expect(type(results) is dict and set(results) == {"bindings"}
           and type(results["bindings"]) is list, "expected results.bindings only")
    rows = results["bindings"]
    for row in rows:
        expect(type(row) is dict and row.keys() <= set(names), "undeclared binding")
        for term in row.values():
            expect(type(term) is dict and all(type(v) is str for v in term.values())
                   and {"type", "value"} <= term.keys(), "invalid RDF term")
            extra = term.keys() - {"type", "value"}
            expect((term["type"] == "uri" and not extra) or
                   (term["type"] == "literal" and extra in (set(), {"datatype"}, {"xml:lang"})),
                   "unexpected RDF term in panel")
    return set(names), rows


def compare(expected, actual):
    fields, want = validate(expected)
    got_fields, got = validate(actual)
    result = {"expected_rows": len(want), "observed_rows": len(got)}
    if fields != got_fields:
        return dict(result, status="wrong_header")
    if want == got:
        return dict(result, status="exact")
    lhs, rhs = (Counter(map(binding_key, rows)) for rows in (want, got))
    status = "wrong_order" if lhs == rhs else "wrong_bag"
    mismatch = next((i for i, pair in enumerate(zip(want, got)) if pair[0] != pair[1]),
                    min(len(want), len(got)))
    return dict(result, status=status, missing_rows=(lhs - rhs).total(),
                extra_rows=(rhs - lhs).total(), first_difference=mismatch)


def grade(cases, results):
    outcomes = {}
    for name, (_, expected, _) in cases.items():
        path = results / (name + ".json")
        try:
            with path.open("rb") as stream:
                data = stream.read(LIMIT + 1)
            expect(len(data) <= LIMIT, "result exceeds 1 MiB")
            actual = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
            outcomes[name] = compare(expected, actual)
        except FileNotFoundError:
            outcomes[name] = {"status": "missing"}
        except (OSError, ValueError, RecursionError) as error:
            outcomes[name] = {"status": "invalid", "error": str(error)[:180]}
    exact = sum(row["status"] == "exact" for row in outcomes.values())
    extras = sorted(p.name for p in results.glob("*.json") if p.stem not in cases)
    return {"assigned": len(cases), "exact": exact, "failed": len(cases) - exact,
            "unassigned_json": extras, "cases": outcomes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("generate", "check", "grade"):
        action = actions.add_parser(name)
        action.add_argument("data", type=Path)
        if name == "grade":
            action.add_argument("results", type=Path)
    args = parser.parse_args()
    try:
        cases, summary = fixture(args.data, args.action == "generate")
        if args.action == "grade":
            report = grade(cases, args.results)
            report["fixture"] = summary
            print(json.dumps(report, sort_keys=True))
            return int(report["failed"] != 0 or bool(report["unassigned_json"]))
        print(json.dumps(summary, sort_keys=True))
        return 0
    except (ValueError, OSError) as error:
        print(f"fixture failure: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
