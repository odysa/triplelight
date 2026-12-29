"""Optional custodian replay of a completed archive. No programs from the archive are executed."""

from io import BytesIO
from pathlib import PurePosixPath
import re

from peeling import certify, closed_walks, require
from report import (MASKS, MIB, ORDER, PRIOR, ROWS, SHARED, TRIPLES, TYPED,
                    check, encode, exact, parse, prior, sha, summary)


def body(raw):
    doc = parse(raw)
    require(set(doc) == {"head", "results"} and set(doc["head"]) == {"vars"}
            and set(doc["results"]) == {"bindings"}, "response envelope")
    columns = doc["head"]["vars"]
    require(type(columns) is list and len(columns) == 1 and type(columns[0]) is str and columns[0],
            "unary projection")
    rows = doc["results"]["bindings"]
    require(type(rows) is list and len(rows) <= 100000, "row budget")
    name = columns[0]
    terms = set()
    for row in rows:
        require(type(row) is dict and set(row) == {name}, "unbound or extra variable")
        cell = row[name]
        require(type(cell) is dict and cell.keys() == {"type", "value"} and cell["type"] == "uri"
                and type(cell["value"]) is str, "term identity")
        iri(cell["value"].encode("utf-8"))
        terms.add(cell["value"])
    require(len(terms) == len(rows), "duplicate answer")
    return name, terms


def typed(result):
    column, terms = result
    rows = sorted(encode([dict(type="uri", value=term)])[:-1] for term in terms)
    return [len(rows), sha(b"\n".join([encode([column])[:-1], *rows]))]


def commitment(answers):
    require(answers.keys() == ROWS.keys(), "missing answers")
    text = "case\trows\ttyped_sha256\n"
    for alias, size in ROWS.items():
        count, h = typed(answers[alias])
        require(size == count, "reference cardinality")
        text += f"{alias}\t{count}\t{h}\n"
    return sha(text.encode("ascii"))


def references(source, panel):
    meta = prior(source)
    pin = dict(meta["inputs"]["study"])["private/SHA256SUMS"]
    directory = exact(panel / "SHA256SUMS", pin=pin)
    values = {}
    for entry in directory.decode("ascii").splitlines():
        digest, name = entry.split("  ")
        require(PurePosixPath(name).name == name and name not in (".", ".."), "panel member")
        values[digest] = exact(panel / name, pin=digest)
    witness = meta["oracle"]
    proof, plan = parse(values[witness["receipt"]]), parse(values[witness["plan"]])
    require(proof["graph"] == witness["graph"] == plan["graph"]["hdt_sha256"] and
            proof["sources"] == witness["sources"] and plan["graph"]["expected_triples"] == TRIPLES,
            "oracle generation")
    refs = {alias: body(values[record["body"]])
            for alias, record in zip(ORDER, [*proof["controls"], proof["target"]], strict=True)}
    require(commitment(refs) == TYPED, "oracle commitments")
    requests = {alias: values[h] for alias, h in zip(ROWS, plan["panel"], strict=True)}
    return proof, plan, refs, requests, pin


def producer(archive, source, folder):
    """Check the pinned private program tree without interpreting its code."""
    inventory = exact(folder / "SHA256SUMS", pin=archive.receipt["source"])
    files = {}
    for line in inventory.decode("ascii").splitlines():
        pin, name = line.split("  ")
        require(PurePosixPath(name).name == name and name not in files, "source inventory")
        files[name] = exact(folder / name, pin=pin)
    require(len(files) == 9 and parse(files["pins.json"]) == archive.receipt["inputs"], "producer inputs")
    require(files["hdt.py"] == exact(source / "oracle/hdt.py") and
            exact(source / "oracle/projection.hpp").startswith(files["layout.hpp"]), "shared HDT decoder")


def check_process(raw, ceiling):
    event = parse(raw)
    require(event["exit"] == 0 and event["timeout"] is False and
            0 < event["peak_darwin_bytes"] <= ceiling, "process status")


class Archive:
    def __init__(self, folder, pin):
        require(re.fullmatch("[0-9a-f]{64}", pin), "custodian receipt")
        self.folder = folder
        self.receipt = parse(exact(folder / "receipt.json", pin=pin))
        self.files = dict(self.receipt["inventory"])
        need = dict(schema="trim-arq-v1", passed=4, receipt=pin)
        require(parse(exact(folder / "complete.json")) == need and not (folder / "failure.json").exists(),
                "incomplete archive")
        for i in range(4):
            require(not (folder / f"case{i}" / "failure.json").exists(), "case failure")

    def take(self, name, cap=2*MIB):
        return exact(self.folder / name, cap, self.files.pop(name))

    def registration(self, proof, panel_digest):
        record = self.receipt
        pins = record["inputs"]
        items = proof["sources"]
        require(record["graph"] == proof["graph"] and pins["private_manifest"] == panel_digest and
                [pins[k] for k in ("original_collector", "original_layout", "original_projection")]
                == [items[k] for k in ("collect.py", "hdt.py", "projection.hpp")], "program ancestry")
        limits = dict(wall=3600, native=2400, java=180, compile=120, smoke=30,
                      native_rss=2048*MIB, java_rss=1536*MIB, python_rss=512*MIB, file_bytes=96*MIB,
                      graph_bytes=32*MIB, reader_bytes=32*MIB, response=4*MIB, material=16*MIB,
                      live_arrays=1664*MIB, edges=250000)
        require(record["limits"] == limits and 0 < record["peak_python_bytes"] <= limits["python_rss"],
                "resource policy")
        expected = dict(kit=record["source"], inputs=pins, graph=proof["graph"],
                        source_bytes=13455782866, limits=limits)
        require(parse(self.take("registration.json")) == expected, "registration")
        require(sha(self.take("projector")) == record["compiler"]["binary"], "projector")
        for command in ("version", "compile", "smoke", "reader"):
            check_process(self.take(command + ".exit"), limits["native_rss"])
            self.take(command + ".err")
            if command != "reader":
                self.take(command + ".out")


def integers(stream, prefix, count):
    line = stream.readline(256)
    cells = line.removesuffix(b"\n").split(b" ")
    require(line.endswith(b"\n") and cells[0] == prefix and len(cells) == count+1 and
            all(re.fullmatch(b"0|[1-9][0-9]{0,11}", x) for x in cells[1:]), "native framing")
    return list(map(int, cells[1:]))


def inputs(archive, proof, plan):
    argv = archive.take("reader.input").split()
    expected = plan["graph"]
    selected = [int(x) for x in argv[70:74]]
    substitutions = [*expected["iri"]["object_ids"], expected["language"]["object_id"]]
    require(len(argv) == 86 and int(argv[1]) == SHARED and int(argv[-2]) == TRIPLES and
            len(set(selected)) == 4 and all(0 < i <= int(argv[3]) for i in selected) and
            list(map(int, argv[15:70])) == sorted(substitutions) and
            argv[6] == expected["iri"]["prefix"].encode(), "reader arguments")
    projection = parse(archive.take("projection.json"))
    stream = BytesIO(archive.take("reader.out", 32*MIB))
    n, m, reserved, *counts = integers(stream, b"H", 11)
    full, local = counts[:4], counts[4:]
    header = dict(shared=n, shared_edges=m, arrays=reserved, predicate_rows=full, local=local)
    require(n == SHARED and sum(local) == m and full == proof["predicate_rows"] and
            all(a <= b for a, b in zip(local, full, strict=True)) and
            24*(n+1) + 8 + 8*m + 16*MIB <= reserved <= 1664*MIB and
            header == projection["header"] and len(projection["boundaries"]) == 4, "header")
    return stream, projection["boundaries"], selected, local


def iri(term):
    require(0 < len(term) <= 8192 and re.match(rb"[a-zA-Z][a-zA-Z0-9+.-]*:", term) and
            not re.search(r'[\x00-\x20\x7f-\x9f<>"{}|^\x60\\]', term.decode("utf-8")), "IRI")
    return term


def graph(stream, payload, mask, local, labels, selected, names, boundary):
    bits, active, sources, sinks, isolated, left, edges = integers(stream, b"B", 7)
    require(mask == bits and active == sum(n for i, n in enumerate(local) if bits & (1 << i)) and
            sources+sinks+isolated+left == SHARED and left <= 100000 and
            left <= edges <= min(250000, active) and active-edges >= sources+sinks, "deletion counts")
    triples, vertices = set(), set()
    data = BytesIO(payload)
    last = (0, 0, 0)
    for _ in range(edges):
        u, p, v = integers(stream, b"E", 3)
        require(1 <= u <= SHARED and 1 <= v <= SHARED and p < 4 and bits & (1 << p), "edge range")
        key = u, selected[p], v
        require(key > last, "edge order")
        last = key
        line = data.readline(25000)
        require(line.startswith(b"<") and line.endswith(b"> .\n"), "RDF framing")
        s, label, o = line[1:-4].split(b"> <")
        require(sha(iri(label)) == labels[p], "predicate assignment")
        for code, term in ((u, s), (v, o)):
            require(names.setdefault(code, iri(term)) == term, "dictionary inconsistency")
        triples.add((u, p, v))
        vertices.update((u, v))
    require(integers(stream, b"F", 1) == [mask] and not data.read(1), "edge inventory")
    material = sum(len(names[node]) for node in vertices)
    require(len(vertices) == left and len(triples) == edges and material <= 16*MIB and
            len(set(names.values())) == len(names), "domain")
    info = dict(active=active, source_only=sources, sink_only=sinks, isolated=isolated,
                residual_nodes=left, residual_triples=edges, mask=mask, graph=sha(payload),
                nt_bytes=len(payload), term_bytes=material)
    require(info == boundary, "projection receipt")
    # No ranks are archived for removed vertices. Certify only the observed fixed point.
    certify(vertices, triples, [], triples)
    positive = closed_walks(vertices, triples)
    for reverse in (False, True):
        neighbors = {v: [] for v in vertices}
        for u, _, v in triples:
            if reverse:
                u, v = v, u
            neighbors[u].append(v)
        reached, todo = set(positive), list(positive)
        while todo:
            for next_node in neighbors[todo.pop()]:
                if next_node not in reached:
                    reached.add(next_node)
                    todo.append(next_node)
        require(reached == vertices, "survivor outside cycle-to-cycle walks")
    return triples, {names[v].decode("utf-8") for v in positive}


def evaluation(archive, folder, request, boundary, mask, reference, pin, predicted):
    require(archive.take(folder + "input/queries/case.rq") == request, "query changed")
    program = archive.take(folder + "UnionJena.java")
    require(sha(program) == archive.receipt["inputs"]["launch_adjusted"], "adapter changed")
    check_process(archive.take(folder + "arq.exit"), 1536*MIB)
    raw = archive.take(folder + "bodies/case.srj", 4*MIB)
    ledger = archive.take(folder + "arq.out")
    rows = [["engine", "5.4.0", "21", "1", "true"],
            ["graph", boundary["graph"], str(boundary["residual_triples"]), "0"],
            ["query", "case", sha(request), "ok", sha(raw), str(len(raw)), "-"], ["end", "0"]]
    require(ledger == "".join("\t".join(row)+"\n" for row in rows).encode("ascii"), "ARQ ledger")
    found = body(raw)
    require(found == reference and found[1] == predicted,
            "reference, ARQ or independent traversal mismatch")
    details = parse(archive.take(folder + "match.json"))
    expected = dict(mask=mask, query=sha(request), body=sha(raw), expected=pin, typed=typed(found),
                    ledger=sha(ledger), stderr=sha(archive.take(folder + "arq.err")))
    require(details == expected, "ARQ comparison receipt")
    return found, details


def reduce(folder, panel, receipt, source, kit=None):
    proof, plan, refs, requests, panel_pin = references(source, panel)
    archive = Archive(folder, receipt)
    archive.registration(proof, panel_pin)
    if kit is not None:
        producer(archive, source, kit)
    stream, boundaries, selected, local = inputs(archive, proof, plan)
    names, answers, cases, comparisons = {}, {}, [], []
    controls = set()
    for i, alias in enumerate(ORDER):
        base = f"case{i}/"
        mask = MASKS[alias]
        boundary = boundaries[i]
        payload = archive.take(base+"input/graph.nt", 32*MIB)
        edges, terms = graph(stream, payload, mask, local, plan["relations"], selected, names, boundary)
        if alias == "A":
            controls = edges
        if alias == "T":
            require(controls <= edges, "singleton lost from union")
        original = [*proof["controls"], proof["target"]][i]
        answers[alias], detail = evaluation(archive, base, requests[alias], boundary, mask, refs[alias],
                                           original["body"], terms)
        comparisons.append(detail)
        cases.append(dict(case=alias, vertices=boundary["residual_nodes"], edges=len(edges), rows=len(terms)))
    require(stream.read(5) == b"END\n" and not archive.files and comparisons == archive.receipt["comparisons"],
            "inventory completeness")
    deleted = {k.removesuffix("_only"): sum(x[k] for x in boundaries)
               for k in ("source_only", "sink_only", "isolated")}
    active = sum(x["active"] for x in boundaries)
    binding = dict(version=1, prior=PRIOR, source=archive.receipt["source"], receipt=receipt, panel=panel_pin)
    result = dict(schema="diagonal-trim-1", cases=cases, deletions=deleted, shared_edge_uses=active,
                  totals=summary(cases, deleted, active), sealed_history=sha(encode(binding)),
                  typed=commitment(answers),
                  qualification=dict(engine="Apache Jena ARQ 5.4.0", processes=4, strict=True,
                                     graph_warnings=0, complete=4, reference_matches=4, independent_matches=4))
    check(result)
    return result
