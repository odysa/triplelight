"""Explicit mappings for every directed graph on three roots and small typed controls."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from factor_diagnostic import encoded, write
from factor_hdt_oracle import Dataset, ask, compile_worker, interpreter, jvm, verify
from factor_scope import digest, require
from run import ISOLATED_BNODES, check_body
from worker import deadline, embedded

DIRECT = 512


def vertex(mask, index):
    return f"urn:v{mask}_{index}"


def adjacent(mask, source, target):
    return bool(mask & 1 << (source * 3 + target))


def graph():
    for mask in range(DIRECT):
        for i in range(3):
            s = vertex(mask, i)
            yield f"<{s}> <urn:domain> <urn:g{mask}> ."
            yield f"<{s}> <urn:key> <urn:root> ."
            for j in range(3):
                if adjacent(mask, i, j):
                    yield f"<{s}> <urn:p> <{vertex(mask, j)}> ."
    for i in range(16):
        yield f"<urn:factor{i}> <urn:unit> <urn:one> ."
    yield "<urn:factor0> <urn:other> <urn:pair0> ."
    yield "<urn:factor0> <urn:other> <urn:pair1> ."
    yield "<urn:factor1> <urn:other> <urn:pair2> ."
    yield '<urn:v0_0> <urn:terms> "1"^^<http://www.w3.org/2001/XMLSchema#integer> .'
    yield '<urn:v0_0> <urn:terms> "01"^^<http://www.w3.org/2001/XMLSchema#integer> .'
    yield '<urn:v0_0> <urn:terms> "un"@fr .'
    yield "<urn:v0_1> <urn:terms> _:one ."


def required(mask):
    return f"?r <urn:domain> <urn:g{mask}> . ?r <urn:key> <urn:root> ."


def select(mask, suffix):
    return f"SELECT * WHERE {{ {required(mask)} {suffix} }}".encode()


def iri(text):
    return dict(type="uri", value=text)


def document(names, bindings):
    return dict(head=dict(vars=names), results=dict(bindings=bindings))


def fixtures(mask):
    variants = {
        "out": ("OPTIONAL { ?r <urn:p> ?u }", ["r", "u"]),
        "in": ("OPTIONAL { ?u <urn:p> ?r }", ["r", "u"]),
        "independent": ("OPTIONAL { ?r <urn:p> ?u } OPTIONAL { ?r <urn:p> ?v }", ["r", "u", "v"]),
        "group": ("OPTIONAL { ?r <urn:p> ?u . ?u <urn:p> ?v }", ["r", "u", "v"]),
        "loop": ("OPTIONAL { ?r <urn:p> ?r }", ["r"]),
        "same": ("?r <urn:key> <urn:root> . OPTIONAL { ?r <urn:p> ?u . ?r <urn:p> ?u }", ["r", "u"]),
    }
    columns = {name: [] for name in variants}
    for src in range(3):
        root = dict(r=iri(vertex(mask, src)))
        links = [i for i in range(3) if adjacent(mask, src, i)]
        incoming = [i for i in range(3) if adjacent(mask, i, src)]
        right = [dict(u=iri(vertex(mask, dst))) for dst in links] or [{}]
        left = [dict(u=iri(vertex(mask, dst))) for dst in incoming] or [{}]
        pairs = [dict(arm, v=iri(vertex(mask, dst))) for arm in right for dst in links] or [{}]
        path = [dict(u=iri(vertex(mask, mid)), v=iri(vertex(mask, dst)))
                for mid in links for dst in range(3) if adjacent(mask, mid, dst)] or [{}]
        for name, witnesses in (("out", right), ("in", left), ("independent", pairs),
                                ("group", path), ("loop", [{}]), ("same", right)):
            columns[name].extend(dict(root, **part) for part in witnesses)
    for name, (suffix, names) in variants.items():
        yield name, select(mask, suffix), document(names, columns[name])


def explicit_bags(answer):
    checked, signatures = Counter(), []
    for mask in range(DIRECT):
        for name, query, expected in fixtures(mask):
            names = set(expected["head"]["vars"])
            target = check_body(encoded(expected), names, 100, len(expected["results"]["bindings"]))
            require(answer(query, names) == target and target["status"] == "ok")
            checked[name] += 1
            signatures.append(target["typed"])
    return dict(graphs=DIRECT, requests=checked, bags=digest(encoded(signatures)))


def role_bags(answer):
    # HDT's subject-only and object-only IDs have overlapping numeric
    # ranges. A literal or an object-only IRI cannot later be a subject.
    variants = [
        (0, "?s <urn:unit> ?v . ?v <urn:unit> ?w . OPTIONAL { ?r <urn:p> ?a }", "rsvwa", 0),
        (0, "OPTIONAL { ?r <urn:terms> ?u . ?u <urn:unit> ?v }", "ruv", 3),
        (0, "OPTIONAL { ?r <urn:terms> ?u }", "ru", 5),
        (0, "?s <urn:unit> ?v . ?s <urn:other> ?w . OPTIONAL { ?r <urn:missing> ?a }", "rsvwa", 9),
        (511, "?u <urn:p> ?r . OPTIONAL { ?u <urn:p> ?v }", "ruv", 27),
    ]
    signatures = []
    for mask, suffix, names, count in variants:
        observed = answer(select(mask, suffix), set(names))
        require(observed["status"] == "ok" and observed["typed"][0] == count)
        signatures.append(observed["typed"])
    return dict(requests=len(variants), bags=digest(encoded(signatures)))


def compare(worker):
    def answer(query, names):
        return verify(*ask(worker, query), names)["bag"]
    return explicit_bags(answer), role_bags(answer)


def arq(program, dataset, root):
    # Run the repository's independent ARQ executor against the same
    # synthetic graph and FOQ only after the witness JVM exits.
    command = [*program, "HdtReference", dataset.file, "10000", "100", "1048576",
               str(dataset.subjects), dataset.index]
    with (root / "arq.log").open("xb") as err, subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err) as worker:
        def answer(query, names):
            with deadline(20):
                reply, body = embedded(worker, query, 1 << 20, "jena")
            require(reply["status"] == "ok")
            return check_body(body, names, 100, reply["jena_rows"], ISOLATED_BNODES)
        try:
            with deadline(60):
                require(worker.stdout.readline(128) == f"ready {dataset.triples}\n".encode())
            results = explicit_bags(answer), role_bags(answer)
            worker.stdin.close()
            require(worker.wait(timeout=10) == 0)
            return results
        finally:
            if worker.poll() is None:
                worker.kill()


def extras(worker):
    # This graph has no outgoing p edge at the selected three roots.
    query = select(0, "OPTIONAL { ?r <urn:terms> ?u }")
    reply, scalar, bag = ask(worker, query)
    verified = verify(reply, scalar, bag, {"r", "u"})
    rows = json.loads(bag)["results"]["bindings"]
    require(verified["count"] == 5 and verified["bag"]["blank_nodes"] == 1)
    require(sum("u" not in row for row in rows) == 1)
    terms = [r["u"] for r in rows if r.get("u", {}).get("type") == "literal"]
    require({item["value"] for item in terms if item.get("datatype", "").endswith("#integer")} == {"1", "01"})
    require({"value": "un", "type": "literal", "xml:lang": "fr"} in terms)

    required_product = "?s <urn:unit> ?v . ?s <urn:other> ?w ."
    tail = "OPTIONAL { ?r <urn:missing> ?u }"
    q = select(0, required_product + " " + tail)
    result = verify(*ask(worker, q), {"r", "s", "u", "v", "w"})
    require(result["count"] == 9 and result["counters"]["leaves"] == 6)
    require(result["bag"]["typed"][0] == 9)
    huge = " ".join(f"?a{i} <urn:unit> ?b{i} ." for i in range(16))
    result = verify(*ask(worker, select(0, huge + " " + tail)), set())
    require(result["count"] == 3 * 16**16 and result["bag_status"] == "oversized_rows")
    require(result["counters"]["leaves"] == 3 + 16 * 16)
    empty = verify(*ask(worker, select(0, "?r <urn:none> <urn:Z> . " + tail)), {"r", "u"})
    require(empty["count"] == empty["bag"]["typed"][0] == 0)
    unsupported = (
        select(0, tail + " FILTER(!BOUND(?u))"),
        select(0, tail + " OPTIONAL { ?r <urn:p> ?u }"),
        select(0, "OPTIONAL { ?t <urn:p> ?u }"),
        select(0, "OPTIONAL { ?r <urn:p>+ ?u }"),
        select(0, "OPTIONAL { ?r ?p ?u }"),
        select(0, "OPTIONAL { ?r <urn:p> ?u OPTIONAL { ?u <urn:p> ?v } }"),
        select(0, "OPTIONAL { ?r <urn:terms> \"1\" }"),
        query.replace(b"SELECT *", b"SELECT DISTINCT *"),
        query + b" LIMIT 2",
    )
    for text in unsupported:
        require(ask(worker, text) == ({"status": "unsupported"}, None, None))
    return dict(typed_terms=5, product=9, beyond_u64=str(result["count"]), empty=0, refused=len(unsupported))


def mapped_control(program, cp, root):
    directory = root / "mapped"
    directory.mkdir()
    nt, snapshot, index = (directory / f"input.{extension}" for extension in ("nt", "hdt", "foq"))
    text = [f"<urn:a> <urn:fixed> <urn:old{i}> ." for i in range(54)]
    text.extend(['<urn:a> <urn:fixed> "original"@fr .', "<urn:b> <urn:fixed> <urn:old0> ."])
    nt.write_text("\n".join(text) + "\n")
    subprocess.run([*program, "TinyHdt", nt, snapshot], check=True, timeout=30, capture_output=True)
    subprocess.run([*program, "HdtIndex", snapshot, index, "56", "2", str(1 << 20)],
                   check=True, timeout=30, capture_output=True)
    result = subprocess.run([*program, "MappingFixture", snapshot], check=True, timeout=20, capture_output=True)
    language, *ids = result.stdout.decode().split()
    require(len(ids) == 54 and len({language, *ids}) == 55)
    replacements = (language, "fr", "es", "urn:alias:", *ids)
    dataset = Dataset(snapshot, index, 56, 2, replacements)
    with interpreter(dataset, cp, directory) as worker:
        for name, word, expected, names in (("old", "<urn:old0>", 0, {"r", "u"}),
                                            ("new", f"<urn:alias:{ids[0]}>", 2, {"r", "u"}),
                                            ("all", "?v", 56, {"r", "u", "v"})):
            query = ("SELECT * WHERE { ?r <urn:fixed> " + word + " OPTIONAL { ?r <urn:none> ?u } }").encode()
            reply, scalar, bag = ask(worker, query)
            answer = verify(reply, scalar, bag, names)
            require(answer["count"] == expected)
            counters = answer["counters"]
            require(counters["raw_constants"] == int(name == "old"))
            require(counters["alias_constants"] == int(name == "new"))
            require(counters["mapped_hits"] == expected)
        rows = json.loads(bag)["results"]["bindings"]
        require(sum(r["v"].get("xml:lang") == "es" for r in rows) == 1)
        require(sum(r["v"]["value"].startswith("urn:alias:") for r in rows) == 55)
    return dict(hidden_source=0, exposed_alias=2, checked_objects=55, mapped_triples=56)


def run(tool, root):
    cp = compile_worker(tool, root)
    program = jvm(cp, root)
    nt, snapshot, index = (root / f"fixture.{extension}" for extension in ("nt", "hdt", "foq"))
    text = ("\n".join(graph()) + "\n").encode()
    nt.write_bytes(text)
    size = text.count(b"\n")
    subjects = DIRECT * 3 + 16
    subprocess.run([*program, "TinyHdt", nt, snapshot], check=True, timeout=30, capture_output=True)
    subprocess.run([*program, "HdtIndex", snapshot, index, str(size), str(subjects), str(1 << 20)],
                   check=True, timeout=30, capture_output=True)
    dataset = Dataset(snapshot, index, size, subjects)
    with interpreter(dataset, cp, root) as worker:
        independent = compare(worker)
        controls = extras(worker)
    require(independent == arq(program, dataset, root))
    observed, roles = independent
    directory = root / "tight"
    directory.mkdir()
    with interpreter(dataset, cp, directory, rows=3, cap=32) as worker:
        for mask, expected, n in ((0, "oversized_bytes", 3), (511, "oversized_rows", 9)):
            query = select(mask, "OPTIONAL { ?r <urn:p> ?u }")
            record = verify(*ask(worker, query, 3, 32), {"r", "u"}, 3, 32)
            require(record["count"] == n and record["bag_status"] == expected)
            controls[expected] = n
    return dict(triples=size, graph=digest(text), explicit=observed, controls=controls,
                roles=roles, arq_matches=sum(observed["requests"].values()) + roles["requests"],
                mapping=mapped_control(program, cp, root))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as root:
        write(args.output, run(args.tool, Path(root)))
