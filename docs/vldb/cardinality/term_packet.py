"""Typed extension controls on a two-triple graph, including lexical aliases and outer joins."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import java, volume_arq, volume_packet, volume_probe
from .capture import canonical
from audit_pack import parse, require, uint
from prepare import digest

XSD = "http://www.w3.org/2001/XMLSchema#"
GRAPH = "".join(f'<urn:s> <urn:p> "{n}"^^<{XSD}integer> .\n' for n in ("01", "1")).encode()
PREFIX = f"PREFIX xsd: <{XSD}> "
PATTERN = "<urn:s> <urn:p> ?x"
SAVED = PATTERN + " BIND(?x AS ?v)"


def literal(text, datatype="integer"):
    return dict(type="literal", datatype=XSD + datatype, value=text)


def cases():
    # Every query projects exactly ?v. None denotes a present solution with that column unbound.
    pair = [literal("01"), literal("1")]
    for name, expression in [
        ("rename", "?x"),
        ("coalesce", "COALESCE(?missing, ?x)"),
        ("conditional", "IF(true, ?x, 1)"),
        ("unary", "+?x"),
        ("nested", "IF(BOUND(?x), COALESCE(?x, 1), 1)"),
    ]:
        yield name, f"SELECT ({expression} AS ?v) {{ {PATTERN} }}", pair
    yield "distinct", f"SELECT DISTINCT (?x AS ?v) {{ {PATTERN} }}", pair
    yield "bind", f"SELECT ?v {{ {SAVED} }}", pair
    yield "chain", f"SELECT (?copy AS ?v) {{ {PATTERN} BIND(?x AS ?copy) }}", pair
    yield "group_key", f"SELECT ?v {{ {PATTERN} }} GROUP BY (?x AS ?v)", pair
    yield "sample", f"SELECT (SAMPLE(?x) AS ?v) {{ {PATTERN} }} GROUP BY ?x", pair
    yield "distinct_count", f"SELECT (COUNT(DISTINCT ?x) AS ?v) {{ {PATTERN} }}", [literal("2")]
    alias = PATTERN + " BIND(?x AS ?a)"
    yield "distinct_alias", f"SELECT (COUNT(DISTINCT ?a) AS ?v) {{ {alias} }}", [literal("2")]
    yield "group_count", f"SELECT (COUNT(*) AS ?v) {{ {alias} }} GROUP BY ?a", [literal("1")] * 2
    yield "same", f"SELECT ?v {{ {SAVED} FILTER(sameTerm(?v, 1)) }}", pair[1:]
    yield "lexical", f'SELECT ?v {{ {SAVED} FILTER(sameTerm(?v, "01"^^xsd:integer)) }}', pair[:1]
    yield "numeric", f"SELECT ?v {{ {SAVED} FILTER(?v = 1) }}", pair
    yield "sideways", f"SELECT ?v {{ VALUES ?v {{ 1 }} {{ {SAVED} }} }}", pair[1:]
    yield "unbound", "SELECT (?absent AS ?v) {}", [None]
    yield "optional", "SELECT (?x AS ?v) { OPTIONAL { <urn:s> <urn:q> ?x } }", [None]
    yield "restored", "SELECT ?v { VALUES ?v { 1 } { BIND(?absent AS ?v) } }", pair[1:]
    yield "duplicate", "SELECT (?x AS ?v) { VALUES ?x { 1 1 } }", [literal("1")] * 2
    yield "empty", "SELECT (1 AS ?v) { <urn:s> <urn:q> ?x }", []
    for name, expression, output in [
        ("add", "?x + 2", literal("3")),
        ("sub", "?x - ?x", literal("0")),
        ("mul", "?x * 3", literal("3")),
        ("div", "?x / 0", None),
        ("cast", "DATATYPE(xsd:float(?x))", dict(type="uri", value=XSD + "float")),
    ]:
        yield name, f"SELECT ({expression} AS ?v) {{ {PATTERN} }}", [output] * 2
    for ty, lexical in [
        ("integer", "+001"),
        ("unsignedByte", "15"),
        ("int", "-003"),
        ("decimal", "-001.200"),
        ("float", "01.00"),
        ("double", "+1.0E2"),
        ("boolean", "1"),
        ("integer", "invalid"),
    ]:
        text = f'"{lexical}"^^xsd:{ty}'
        expected = [literal(lexical, ty)]
        name = f"{ty}_{lexical}"
        yield name + "_select", f"SELECT ({text} AS ?v) {{}}", expected
        yield name + "_bind", f"SELECT ?v {{ BIND({text} AS ?v) }}", expected
        yield name + "_values", f"SELECT (?x AS ?v) {{ VALUES ?x {{ {text} }} }}", expected


def direct_controls():
    """Appended after the first 51 outcomes to separate direct and aliased filters."""
    pair = [literal("01"), literal("1")]
    root = "<urn:s> <urn:p> ?v"
    yield "direct", f"SELECT ?v {{ {root} }}", pair
    yield "direct_lexical", f'SELECT ?v {{ {root} FILTER(sameTerm(?v, "01"^^xsd:integer)) }}', pair[:1]
    yield "direct_same", f"SELECT ?v {{ {root} FILTER(sameTerm(?v, 1)) }}", pair[1:]
    yield "direct_numeric", f"SELECT ?v {{ {root} FILTER(?v = 1) }}", pair
    yield "sideways_constant", 'SELECT ?v { VALUES ?v { 1 } { BIND("01"^^xsd:integer AS ?v) } }', []
    yield "named_blank", f'SELECT ?v {{ {SAVED} BIND(BNODE("k") AS ?b) FILTER(isBlank(?b)) }}', pair
    yield "named_node", "SELECT (<urn:id:%37> AS ?v) {}", [dict(type="uri", value="urn:id:%37")]
    yield "bound_scope", "SELECT ?v { VALUES ?x { UNDEF } BIND(?x AS ?v) FILTER(!BOUND(?v)) }", [None]


def packet():
    expected, queries = {}, []
    for label, query, terms in (*cases(), *direct_controls()):
        require(label not in expected, "duplicate case")
        rows = [dict(v=t) if t else {} for t in terms]
        body = canonical(dict(head=dict(vars=["v"]), results=dict(bindings=rows)))
        expected[label] = volume_packet.typed(body, False)
        queries.append(PREFIX + query)
    return queries, expected


def score(expected, responses):
    labels, raw = {}, {}
    for (name, desired), (status, data, n) in zip(expected.items(), responses, strict=True):
        raw[name] = [status, None if data is None else data.hex(), n]
        actual = None
        if status == "ok":
            try:
                answer = parse(data)
                require(answer["head"]["vars"] == ["v"], "wrong projection")
                require(all(set(r) <= {"v"} for r in answer["results"]["bindings"]), "unexpected binding")
                actual = volume_packet.typed(data, False)
                require(n is None or (uint(n) and n == actual[0]), "row header mismatch")
                status = "match" if actual == desired else "different"
            except (KeyError, TypeError, ValueError, AssertionError):
                status = "invalid"
        labels[name] = [status, actual]
    return dict(results=labels, status=Counter(s[0] for s in labels.values()), raw=raw)


def run(directory, native, tool, initial=False):
    queries, expected = packet()
    if initial:
        expected = {key: expected[key] for key, _, _ in cases()}
        queries = queries[:len(expected)]
    arms = {}
    if native:
        revision, binaries = volume_probe.verified(native)
        source = dict(revision=revision, binaries=binaries, limits=volume_probe.LIMITS)
        env = volume_probe.build(native, directory, GRAPH)
        for name, binary in volume_probe.MODES.items():
            responses = volume_probe.worker_replies(name, native / binary, directory, env, 2, queries)
            arms[name] = score(expected, responses)
    else:
        directory.mkdir()
        runtime = volume_arq.compile_memory(tool, directory)
        source = dict(arq="4.3.2", jars=java.PIN, memory=digest(volume_arq.MEMORY.read_bytes()))
        graph = directory / "graph.nt"
        graph.write_bytes(GRAPH)
        mapped = directory / "graph.hdt"
        java.execute(directory, "pack", [*runtime, "TinyHdt", graph, mapped])
        for name, file in (("memory", graph), ("hdt", mapped)):
            responses = volume_arq.ask(directory, "request-" + name, runtime, file, 2, queries, model=name == "memory")
            arms[name] = score(expected, responses)
    if initial:
        # The original 51-case receipt kept typed hashes and all nonmatching bodies.
        for result in arms.values():
            raw = result.pop("raw")
            result["details"] = {key: dict(status=status, body_hex=raw[key][1])
                                 for key, (status, _) in result["results"].items() if status != "match"}
    return dict(graph=digest(GRAPH), requests=digest(canonical(queries)), expected=expected, source=source,
                arms=arms)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--initial", action="store_true")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--native", type=Path)
    group.add_argument("--tool", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.directory, args.native, args.tool, args.initial), indent=2, sort_keys=True))
