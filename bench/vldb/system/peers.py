"""Frozen training workload, graph probes and typed-answer contract for the six servers."""
from hashlib import sha256
import json
import re

import fixtures
from engines.measure import QLEVER, VIRTUOSO, VIRT_SETTINGS
from layout_oracle import iri, signature

SIZE = 257
ENGINES = ("base", "candidate", "oxigraph", "fuseki", "qlever", "virtuoso")
PASSES = 4
PROBE = b"SELECT ?s ?p ?o WHERE { ?s ?p ?o . }"
BODY_LIMIT = 32 << 20
REQUEST_SECONDS = 30
MEMORY_MIB = 24576
CPU_COUNT = 4
SCRATCH_BYTES = 2 << 30
NATIVE = {
    "oxigraph": "0798be325c7dde0faa58392435653736b67bf4c7b897d39267feb20e4d740ae2",
    "apache-jena-6.4.0/lib/jena-core-6.4.0.jar": "cdb59a9a2a1bd64e606b1f03753d78272c658331d8c67a72235f73c2ebb89a33",
    "apache-jena-fuseki-6.4.0/fuseki-server.jar": "c1cb72b0594597271d45445b755d2753ff1abb142a301ac212cc22c92ce773da",
}
BUILD_FLAGS = {"TL_SHARED_POS", "TL_ADAPTIVE", "TL_POS_CALL_BYTES", "TL_TERM_PACK", "TL_BUILD_RUNS"}
QUERY_FLAGS = {"TL_CRJ", "TL_CRJ_FACTOR", "TL_CRJ_SWEEP", "TL_FACTOR_COUNT", "TL_REPR_INTERSECT",
               "TL_PACKED_TAIL", "TL_PACKED_SOURCE", "TL_CRJ_FRAME", "TL_PACKED_LAYOUT", "TL_PACKED_BORROW",
               "TL_PACKED_GAPS"}


def require(condition, why):
    if not condition:
        raise ValueError(why)


def digest(raw):
    return sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def line(value):
    return (json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n").encode()


def unique(kv):
    obj = dict(kv)
    require(len(kv) == len(obj), "duplicate JSON key")
    return obj


def invalid(_):
    raise ValueError("nonfinite JSON value")


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def uint(value, floor=0):
    return type(value) is int and floor <= value < 1 << 64


def sha(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value)


def revision(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{40}", value)


def policy(raw, expected):
    controls = parse(raw)
    require(digest(raw) == expected and encoded(controls) == raw, "policy hash or spelling")
    require(isinstance(controls, dict) and controls.keys() == {"build", "query"}, "separate build and query flags")
    for scope, flags in (("build", BUILD_FLAGS), ("query", QUERY_FLAGS)):
        opts = controls[scope]
        require(isinstance(opts, dict) and opts.keys() <= flags
                and all(isinstance(v, str) and re.fullmatch("[A-Za-z0-9_-]{1,40}", v) for v in opts.values()),
                "unregistered engine option")
    return controls


def schedule():
    """Rotate by graph then mirror, balancing position within each graph."""
    for offset, family in enumerate(fixtures.TRAIN_FAMILIES):
        i = offset % len(ENGINES)
        order = ENGINES[i:] + ENGINES[:i]
        for arm in (*order, *reversed(order)):
            yield [family, arm]


def graph_answer(path):
    # Every training term is a generated IRI. The SPARQL bag sorts columns o, p, s.
    triples = []
    for row in path.read_text().splitlines():
        s, p, o, dot = row.split()
        require(dot == "." and all(re.fullmatch(r"<urn:[\w:-]+>", x) for x in (s, p, o)), "non-fixture term")
        triples.append([iri(x[1:-1]) for x in (o, p, s)])
    return signature(["o", "p", "s"], sorted(triples))


def inputs(folder):
    """Write training graphs and return only the immutable public fields for each query."""
    result = {}
    for family in fixtures.TRAIN_FAMILIES:
        root = folder / family
        record = fixtures.generate(root, family, SIZE)
        graph = graph_answer(root / "graph.nt")
        require(graph[0] == record["triples"] and len(record["cases"]) == 9, "fixture cardinality")
        probe = dict(id="graph", variables=["s", "p", "o"], typed=graph, query_sha256=digest(PROBE))
        cases = [{k: q[k] for k in ("id", "variables", "typed", "query_sha256")} for q in record["cases"]]
        result[family] = dict(graph_sha256=record["graph_sha256"], cases=[probe, *cases])
    return result


def fixed(graphs, *, legacy=False):
    version = "system-peers-v1" if legacy else "system-peers-v2"
    return dict(format=version, graphs=graphs, split="train", size=SIZE, schedule=list(schedule()),
                warmups=1, timed_passes=PASSES - 1, body_bytes=BODY_LIMIT, request_seconds=REQUEST_SECONDS,
                threads=CPU_COUNT, memory_mib=MEMORY_MIB, swap_bytes=0, scratch_budget=SCRATCH_BYTES,
                triplelight=dict(stats=False, cache_mib=MEMORY_MIB // 2), native_sha256=NATIVE,
                docker=dict(qlever=QLEVER, virtuoso=VIRTUOSO), virtuoso_settings=VIRT_SETTINGS,
                qlever_cache="clear-before-each", oxigraph="optimized", fuseki="tdb2-stats")


def bag(body, *, qlever=False, virtuoso=False):
    """Commit to sorted column names and every complete typed row, retaining duplicates."""
    require(not (qlever and virtuoso), "ambiguous result profile")
    data = parse(body)
    require(isinstance(data, dict) and data.keys() == ({"head", "results", "meta"} if qlever else {"head", "results"}),
            "SELECT envelope")
    head, result = data["head"], data["results"]
    # Only the pinned Virtuoso endpoint may report these exact two flags.
    # Neither flag is allowed to change term, ordering or multiplicity checks.
    if virtuoso and isinstance(result, dict) and result.keys() != {"bindings"}:
        require(result.keys() == {"bindings", "distinct", "ordered"}
                and result["distinct"] is False and result["ordered"] is True, "Virtuoso metadata")
        result = {"bindings": result["bindings"]}
    require(isinstance(head, dict) and head.keys() <= {"vars", "link"} and head.get("link", []) == []
            and isinstance(result, dict) and result.keys() == {"bindings"}, "SELECT structure")
    names, rows = head["vars"], result["bindings"]
    require(isinstance(names, list) and all(isinstance(k, str) and re.fullmatch("[a-z]+", k) for k in names)
            and len(names) == len(set(names)) and isinstance(rows, list), "SELECT columns or rows")
    if qlever:
        meta = data["meta"]
        require(isinstance(meta, dict) and meta.keys() == {"query-time-ms", "result-size-total", "warnings"}
                and uint(meta["query-time-ms"]) and uint(meta["result-size-total"])
                and meta["result-size-total"] == len(rows) and meta["warnings"] == [], "QLever metadata")
    names = sorted(names)
    formatted = []
    for row in rows:
        require(isinstance(row, dict) and row.keys() <= set(names), "unexpected binding")
        for term in row.values():
            require(isinstance(term, dict) and {"type", "value"} <= term.keys() <= {"type", "value", "datatype"}
                    and all(isinstance(v, str) for v in term.values()), "bad RDF term")
            if term["type"] == "uri":
                require("datatype" not in term and re.fullmatch(r"urn:[\w:-]+", term["value"]), "fixture IRI")
            else:
                require(term["type"] in {"literal", "typed-literal"} and re.fullmatch(r"[-+.0-9eE]{1,50}", term["value"])
                        and ("datatype" not in term or re.fullmatch(r"http://www\.w3\.org/2001/XMLSchema#\w+",
                                                                   term["datatype"])), "unexpected RDF term")
        formatted.append(line([row.get(name) for name in names])[:-1])
    return b"\n".join([json.dumps(names).encode(), *sorted(formatted)])


def classify(spec, raw):
    """Type-preserving comparison. A numeric explanation never upgrades a mismatch."""
    count = raw.count(b"\n")
    actual = [count, digest(raw)]
    result = dict(typed=actual, status="ok" if actual == spec["typed"] else "mismatch")
    if spec["variables"] == ["count"] and raw.startswith(b'["count"]\n') and count == 1:
        value, = parse(raw.split(b"\n", 1)[1])
        if isinstance(value, dict) and re.fullmatch("0|[1-9][0-9]{0,19}", value.get("value", "")):
            standard = dict(type="literal", datatype="http://www.w3.org/2001/XMLSchema#integer", value=value["value"])
            result["count_term"] = value
            if result["status"] == "mismatch" and digest(b'["count"]\n' + line([standard])[:-1]) == spec["typed"][1]:
                result["status"] = "count_representation"
    return result


def slots(plan, index):
    """Rotate the engine order by graph. The return sweep also reverses query positions."""
    family, arm = plan["schedule"][index]
    cases = plan["graphs"][family]["cases"]
    yield -1, cases[0]
    n = len(plan["schedule"]) // len(plan["graphs"])
    ordered = cases[1:] if index % n < n // 2 else cases[:0:-1]
    for iteration in range(plan["warmups"] + plan["timed_passes"]):
        for case in ordered:
            yield iteration, case
