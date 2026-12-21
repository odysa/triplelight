"""Cross-check nested OPTIONAL, MINUS and projected subqueries with explicit tiny typed bags."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import mutations, nested
from .mutations import A, B, C, D, E, P, Q, R, U, select
from ..cardinality import volume_arq
from ..cardinality.capture import canonical
from ..cardinality.volume_packet import INTEGER, json_term, typed
from audit_pack import require
from prepare import digest

K, T, W = "<urn:boundary:k>", "<urn:boundary:t>", "<urn:boundary:w>"
GRAPH = ((A, R, K), (B, P, C), (B, P, D), (E, Q, K), (A, Q, U), (B, T, K))


def questions():
    left, middle = f"?x {R} {K}", f"{B} {P} ?y"
    other, shared, absent = [f"?x {Q} {obj}" for obj in (K, U, W)]
    one = [dict(x=A)]
    both = [dict(x=A, y=y) for y in (C, D)]
    profile = ["x", "y"]

    def arm(inner):
        return left + " OPTIONAL { " + inner + " }"

    def nested_body(inner):
        return middle + " OPTIONAL { " + inner + " }"

    conflict = nested_body(other)
    yield "conflict", select(arm(conflict)), profile, one
    yield "compatible", select(arm(nested_body(shared))), profile, both
    yield "unbound-inner", select(arm(nested_body(absent))), profile, both
    yield "mixed", select(arm(nested_body(f"?x {Q} ?z"))), [*profile, "z"], [dict(row, z=U) for row in both]
    yield "flattened", select(arm(middle) + " OPTIONAL { " + other + " }"), profile, both
    yield "nested-join", select(left + " . { " + conflict + " }"), profile, []
    yield "swapped-join", select("{ " + conflict + " } " + left), profile, []
    yield "inner-only", select(conflict), profile, [dict(x=E, y=y) for y in (C, D)]
    projected = "SELECT DISTINCT ?y WHERE { " + conflict + " }"
    yield "hidden-outer-name", select(arm(projected)), profile, both
    yield "distinct-subquery", select(arm(projected.replace("?y WHERE", "?x ?y WHERE"))), profile, one
    yield "distinct-projection", "SELECT DISTINCT ?x WHERE { " + arm(conflict) + " }", ["x"], one
    yield "outer-projection", "SELECT ?x WHERE { " + arm(conflict) + " }", ["x"], one
    yield "outer-multiplicity", "SELECT ?x WHERE { " + arm(middle) + " }", ["x"], one * 2
    union = "{ " + conflict + " } UNION { " + f"{B} {T} ?y" + " }"
    yield "union", select(arm(union)), profile, [dict(x=A, y=K)]
    minus = middle + " MINUS { "
    yield "minus-disjoint", select(arm(minus + shared + " }")), profile, both
    yield "minus-shared", select(arm(minus + other + " . " + middle + " }")), profile, one
    yield "minus-one", select(arm(minus + other + f" . ?y {Q} {W}" + " }")), profile, both
    yield "filter-join", select(arm(middle + f" FILTER(?x = {A})")), profile, both
    yield "filter-reject", select(arm(middle + f" FILTER(?x = {E})")), profile, one
    yield "bind-unbound", select(arm(middle + " BIND(?x AS ?z)")), [*profile, "z"], both
    expression = f" BIND(IF(BOUND(?x), {W}, {K}) AS ?z)"
    yield "bind-scope", select(arm(middle + expression)), [*profile, "z"], [dict(row, z=K) for row in both]


def packets(suite):
    raw = "".join(" ".join(row) + " .\n" for row in GRAPH).encode()
    probes = [(name, query, names, [{k: json_term(v) for k, v in row.items()} for row in rows])
              for name, query, names, rows in questions()]
    yield "scope", raw, len(GRAPH), probes
    yield from nested.local()
    if suite:
        graph, tests = nested.w3c(suite)
        yield "w3c", graph, 4, tests


def companions(tests):
    for label, query, names, rows in tests:
        yield label, query, names, rows
        if query.startswith("SELECT *") or query.startswith("PREFIX"):
            other = query.replace("SELECT *", "SELECT (COUNT(*) AS ?n)", 1)
            yield label + "-count", other, ["n"], [{"n": json_term(f'"{len(rows)}"^^<{INTEGER}>')}]


def disk(folder, work, suite, *, embedded=False):
    revision, binaries = nested.volume_probe.verified(folder)
    work.mkdir()
    arms = {label: nested.run_one(folder, work, label, data, n, tests, expand=companions, embedded=embedded)
            for label, data, n, tests in packets(suite)}
    return dict(revision=revision, binaries=binaries, limits=nested.volume_probe.LIMITS,
                suite=nested.PIN if suite else None, trials=arms)


def capture(work, suite, binary, tool):
    work.mkdir()
    if binary is not None:
        binary = binary.resolve()
        engine = {"native_sha256": digest(binary.read_bytes())}
    else:
        runtime = volume_arq.compile_memory(tool, work)
        engine = {"arq": "4.3.2", "dependency": volume_arq.java.PIN}
    records = {}
    for label, data, size, probes in packets(suite):
        graph = work / (label + (".ttl" if label == "w3c" else ".nt"))
        graph.write_bytes(data)
        tests = list(companions(probes))
        texts = [q for _, q, _, _ in tests]
        if binary is not None:
            answers = (mutations.native(binary, graph, query) for query in texts)
        else:
            answers = volume_arq.ask(work, label, runtime, graph, size, texts, model=True)
        for (tag, query, names, rows), (status, body, _) in zip(tests, answers, strict=True):
            wanted = dict(head=dict(vars=names), results=dict(bindings=rows))
            expected = typed(canonical(wanted), False)
            result = typed(body, False) if body else None
            if status == "ok":
                status = "match" if result == expected else "different"
            record = dict(status=status, expected=expected, actual=result, query_sha256=digest(query.encode()),
                          graph_sha256=digest(data))
            if label != "w3c":
                record.update(query=query, answers=wanted)
                if body and status == "different":
                    record["observed"] = json.loads(body)
            require(tag not in records, "duplicate trial")
            records[tag] = record
    return dict(**engine, suite=nested.PIN if suite else None, cases=records,
                outcomes=Counter(r["status"] for r in records.values()))


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("scratch", type=Path)
    args.add_argument("--w3c", type=Path)
    methods = args.add_mutually_exclusive_group(required=True)
    methods.add_argument("--binary", type=Path)
    methods.add_argument("--release", type=Path)
    methods.add_argument("--embedded", type=Path)
    methods.add_argument("--arq", type=Path)
    options = args.parse_args()
    if options.release or options.embedded:
        output = disk(options.release or options.embedded, options.scratch, options.w3c,
                      embedded=bool(options.embedded))
    else:
        output = capture(options.scratch, options.w3c, options.binary, options.arq)
    print(json.dumps(output, sort_keys=True, indent=2))
