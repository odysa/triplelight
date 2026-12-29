"""Offline registration and grading for strict, ordinary union-diagonal peers. No process launches."""
from collections import Counter
import argparse
import csv
import gzip
from itertools import permutations
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "support"))
import accounting
import framed
import arq_model as model
from arq_model import check, digest, file_hash, parse, wire

INPUTS = "e1acb94daf79d36c2863942ae4cea936222737bbb177a9d29407bf20724f1bc0"
SOURCE = "1ba7ec87fc761824bb45d12b7c8afa795170ea5d534bdfc64823f20b089b6abe"
PROFILES = ("small", "expanded")
TIMED = {"acyclic", "base", "blank_mixed", "dense", "duplicate", "eight", "mixed",
         "mixed_reverse", "no_candidates", "skew", "swapped"}
ORDER = ("SUOA", "UASO", "AOUS", "OSAU")
GATES = {"count": "SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }", "graph": "SELECT ?s ?p ?o WHERE { ?s ?p ?o }"}
MIB = 1 << 20
XSD = "http://www.w3.org/2001/XMLSchema#integer"


def seal():
    check(file_hash(HERE / "inputs.sha256") == INPUTS and file_hash(HERE / "source.sha256") == SOURCE,
          "registration pins")
    for line in (HERE / "inputs.sha256").read_text().splitlines():
        pin, member = line.split("  ")
        path = HERE / member
        check(path.resolve() == path and file_hash(path) == pin, "changed member")


def read_reference(profile, graph, cases):
    """Check every archived Jena record against the registered query and response."""
    path = HERE / "inputs" / profile / "arq.json.gz"
    with gzip.open(path, "rb") as stream:
        doc = parse(stream.read(8 * MIB))
    files = doc["files"]
    context = parse(files["context.json"].encode())
    g = digest(graph)
    size = graph.count(b"\n")
    check(doc["rc"] == 0 and context["verified_after"] is True, "unverified Jena receipt")
    check(context["inputs"] == dict(mode="strict", scale=1 if profile == "small" else 8,
                                   pressure=0, graph=g, triples=size, bundle=digest(wire(cases)),
                                   queries={k: digest(v["query"].encode()) for k, v in cases.items()}),
          "Jena input drift")
    ledger = [row.split("\t") for row in files["ledger.tsv"].splitlines()]
    check(ledger[:2] == [["engine", "5.4.0", "21", "1", "true"], ["graph", g, str(size), "0"]]
          and ledger[-1] == ["end", "0"], "ARQ version, graph or failures")
    expected = {k: c["expected"] for k, c in cases.items()}
    strict = {k for k, c in cases.items() if c["order"]}
    results = {}
    for name, line in zip(sorted(cases), ledger[2:-1], strict=True):
        body = files["bodies/" + name + ".srj"].encode()
        check(line == ["query", name, digest(cases[name]["query"].encode()), "ok", digest(body),
                       str(len(body)), "-"], "ARQ body")
        terms = model.srj(body)
        check(model.score(name, terms, expected, strict)["semantic"], "ARQ/model disagreement")
        results[name] = terms
    return results


def inputs():
    seal()
    profiles = {}
    rows = csv.DictReader((HERE / "inputs/profiles.tsv").read_text().splitlines(), delimiter="\t")
    for label, row in zip(PROFILES, rows, strict=True):
        check(row["name"] == label and row["pressure"] == row["boundary_depth"] == "0", "profile")
        directory = HERE / "inputs" / label
        graph = (directory / "graph.nt").read_bytes()
        raw = (directory / "cases.json").read_bytes()
        cases = parse(raw)
        check(len(cases) == 27 and {k for k, v in cases.items() if v["group"]} == TIMED, "roster")
        check(digest(graph) == row["graph_sha256"] and digest(raw) == row["cases_sha256"]
              and graph.count(b"\n") == int(row["triples"]), "graph or queries")
        check(all(model.TRIPLE.fullmatch(line) for line in graph.decode().splitlines()), "graph alphabet")
        arq = read_reference(label, graph, cases)
        profiles[label] = dict(graph=graph, cases=cases, arq=arq)
    return profiles


def schedule(data, apis):
    jobs = []
    for block in range(13):
        for label in PROFILES if block % 2 else PROFILES[::-1]:
            cases = data[label]["cases"]
            if not block:
                order = ["graph", *sorted(cases)]
            else:
                seed = f"union-return-342-v1:{(block - 1) // 2}:"
                order = ["count", *sorted(TIMED, key=lambda x: digest((seed + x).encode()), reverse=block % 2 == 0)]
            arms = ORDER[(block - 1) % 4] if block else "ASOU"
            for api in apis if block % 2 else apis[::-1]:
                for arm in arms if api == "owned" else arms[::-1]:
                    jobs.append(dict(id=f"{len(jobs) + 1:03d}", profile=label, block=block, api=api, arm=arm,
                                     order=order))
    return jobs


def calls(job):
    for phase in ("first", "repeat"):
        for index, name in enumerate(job["order"]):
            yield phase, index, name


def query(panel, name):
    return (GATES[name] if name in GATES else panel["cases"][name]["query"]).encode()


def graph_check(graph, body):
    """Verify all named triples, then the nine blank-containing triples up to a bijection."""
    check(0 < len(body) <= 32 * MIB, "wire cap")
    data = parse(body)
    check(set(data) == {"head", "results"} and set(data["results"]) == {"bindings"}, "graph envelope")
    cols = data["head"]["vars"]
    check(set(data["head"]) == {"vars"} and sorted(cols) == ["o", "p", "s"], "graph header")
    bindings = data["results"]["bindings"]
    check(type(bindings) is list and len(bindings) == graph.count(b"\n"), "graph cardinality")

    def term(cell):
        check(set(cell) == {"type", "value"} and type(cell["value"]) is str, "graph cell")
        value = cell["value"]
        if cell["type"] == "uri":
            check(model.NAME.fullmatch(value), "alien IRI")
            return "<" + value + ">"
        check(cell["type"] == "bnode" and value and not re.search(r"\s", value), "blank term")
        return "_:" + value

    actual, reference = [], []
    for row in bindings:
        check(set(row) == {"s", "p", "o"}, "missing graph term")
        actual.append(tuple(term(row[k]) for k in ("s", "p", "o")))
    for line in graph.decode().splitlines():
        s, p, o, _ = line.split(" ")
        reference.append((s, p, o))

    def split(edges):
        plain, anonymous = Counter(), Counter()
        for edge in edges:
            bucket = anonymous if any(x.startswith("_:") for x in edge) else plain
            bucket[edge] += 1
        labels = sorted({x for edge in anonymous for x in edge if x.startswith("_:")})
        return plain, anonymous, labels

    plain, rel, labels = split(actual)
    target, wanted, names = split(reference)
    check(plain == target and len(labels) == len(names) == 5, "named triples or blank count")
    for perm in permutations(names):
        mapping = dict(zip(labels, perm, strict=True))
        mapped = Counter({tuple(mapping.get(x, x) for x in edge): count for edge, count in rel.items()})
        if mapped == wanted:
            return len(bindings)
    raise ValueError("non-isomorphic blank subgraph")


def grade(panel, job, name, body, trace=b"", reported=None):
    check(type(body) is bytes and 0 < len(body) <= 32 * MIB, "response length")
    result = dict(bytes=len(body), sha256=digest(body))
    if name in GATES:
        check(b"DIAGONAL342" not in trace, "marker on graph probe")
        if name == "graph":
            size = graph_check(panel["graph"], body)
        else:
            value = str(panel["graph"].count(b"\n"))
            n = dict(type="literal", value=value, datatype=XSD)
            check(parse(body) == dict(head=dict(vars=["n"]), results=dict(bindings=[dict(n=n)])), "count gate")
            size = 1
        result.update(status="gate", rows=size)
    else:
        cases = panel["cases"]
        terms = model.srj(body)
        size = len(terms)
        expected = {k: case["expected"] for k, case in cases.items()}
        strict = {k for k, case in cases.items() if case["order"]}
        score = model.score(name, terms, expected, strict)
        wanted = panel["arq"][name]
        same_bag = model.bag(wanted) == model.bag(terms)
        same_order = model.sequence(wanted) == model.sequence(terms)
        match = same_bag and (name != "ordered" or same_order)
        correct = score["semantic"] and (match or name in model.SLICES)
        if job["arm"] != "O":
            correct = correct and score["registered"]
            result["trace"] = accounting.marker(job, cases[name], trace)
        else:
            check(b"DIAGONAL342" not in trace, "marker on peer")
        result.update(rows=size, status="match" if correct else "wrong_answer",
                      arq_exact=match, semantic=score["semantic"], same_order=same_order,
                      tl_order=score["registered"] if job["arm"] != "O" else None, mode=score["mode"])
    if reported is not None:
        check(type(reported) is int and reported == size, "native row count")
    return result


def treatment(job):
    env = {"RAYON_NUM_THREADS": "1"}
    if job["arm"] == "A":
        env["TL_PATH_UNION"] = "adaptive"
    if job["arm"] != "O" and job["block"] == 0:
        env["TL_PATH_UNION_TRACE"] = "1"
    if job["api"] == "owned":
        env["TL_EXPORT_PIPE"] = "1"
        if job["arm"] != "O":
            env["BENCH_CACHE_MIB"] = "32"
    elif job["arm"] != "O":
        env["TRIPLELIGHT_HOST"] = "127.0.0.1"
    return env


def command(job, exe, store, *, port=None, out=None, queries=None):
    """Return argument vectors only. Never launch an executable."""
    if job["api"] == "owned":
        check(out is not None and queries is not None, "owned paths")
        return [exe, store, "owned", "passes", out, *[queries / (k + ".rq") for k in job["order"]]]
    check(type(port) is int and 1024 <= port < 65536, "port")
    if job["arm"] == "O":
        return [exe, "serve-read-only", "--location", store, "--bind", f"127.0.0.1:{port}", "--timeout-s", "10"]
    return [exe, "serve", store, str(port), "--disk", "--no-stats", "--cache-mb=32", "--query-memory-mb=64",
            "--query-timeout=10"]


def form(job, text):
    return ("/query" if job["arm"] == "O" else "/sparql", urlencode({"query": text}).encode("ascii"),
            {"Accept": "application/sparql-results+json", "Content-Type": "application/x-www-form-urlencoded",
             "Accept-Encoding": "identity"})


def read_http(response):
    """Bounded drain after HTTP headers, inside the caller's whole-exchange deadline."""
    raw = framed.read(response, 32 * MIB)
    media = response.headers.get_content_type()
    return response.status, media, raw


def finish_http(panel, job, name, observed, trace=b""):
    """Score one retained full HTTP response after stopping the timer and closing the socket."""
    check(job["api"] == "http", "wrong interface")
    code, media, raw = observed
    if code != 200 or media not in {"application/sparql-results+json", "application/json"}:
        return dict(status="http_error" if code != 200 else "wrong_mime", code=code, media=media,
                    sha256=digest(raw), bytes=len(raw))
    return dict(code=code, media=media, **grade(panel, job, name, raw, trace))


def owned(stream, panel, job):
    """Decode a bounded saved merged stdout/stderr stream. The caller records raw bytes on every failure."""
    check(job["api"] == "owned", "wrong transport")
    line = stream.readline(1024)
    prefix = b"Oxigraph read-only open in " if job["arm"] == "O" else b"open and statistics in "
    check(line.startswith(prefix) and line.endswith(b"\n"), "opening marker")
    last = 0
    for phase, index, name in calls(job):
        trace = bytearray()
        line = stream.readline(1024)
        while line.startswith(b"DIAGONAL342 "):
            check(len(trace) < 8192 and line.endswith(b"\n"), "trace size")
            trace.extend(line)
            line = stream.readline(1024)
        match = re.fullmatch(rb"BODY ([1-9][0-9]{0,7})\n", line)
        check(match and int(match[1]) <= 32 * MIB, "bad owned body header")
        size = int(match[1])
        body = stream.read(size)
        check(len(body) == size, "truncated body")
        timing = stream.readline(256)
        check(re.fullmatch(rb"[0-9]{1,20}( [0-9]{1,20}){5}\n", timing), "owned timing header")
        q, turn, count, ns, drop, begin = map(int, timing.split())
        check((q, turn) == (index, int(phase == "repeat")) and ns > 0 and begin >= last, "position or clock")
        last = begin + ns + drop
        verdict = grade(panel, job, name, body, bytes(trace), count)
        yield dict(name=name, phase=phase, native_ns=ns, drop_ns=drop, begin_ns=begin, **verdict)
    check(stream.read(1) == b"", "trailing output")


def design(data, apis):
    jobs = schedule(data, apis)
    types = Counter("gates" if key in GATES else ("timed" if job["block"] else "diagnostic")
                    for job in jobs for _, _, key in calls(job))
    return dict(schema="diagonal-peer-proposal-348-v1", apis=apis, inputs=INPUTS, source=SOURCE,
                parser=file_hash(HERE / "protocol.py"), jobs=jobs, counts=dict(types),
                policy=dict(cpus="same host and boot", rayon=1, timeout_s=10, client_s=13, cache_mib=32,
                            http_query_mib=64, maximum_bytes=32 * MIB, maximum_rows=100000, passes=2,
                            arm_order=ORDER, order_seed="union-return-342-v1", oxigraph="0.5.14",
                            mandatory_prerequisite="separate runtime and executable pin registration"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", choices=("http", "owned", "both"), default="both")
    parser.add_argument("--out", type=Path, help="write new assignment bundle without starting any process")
    args = parser.parse_args()
    data = inputs()
    apis = ("owned", "http") if args.api == "both" else (args.api,)
    plan = design(data, apis)
    if args.out:
        os.umask(0o077)
        args.out.mkdir(mode=0o700)
        for profile, items in data.items():
            directory = args.out / profile
            directory.mkdir()
            (directory / "graph.nt").write_bytes(items["graph"])
            for name in (*items["cases"], *GATES):
                (directory / (name + ".rq")).write_bytes(query(items, name))
        (args.out / "design.json").write_bytes(wire(plan))
    print(wire(dict(sha256=digest(wire(plan)), workers=len(plan["jobs"]), **plan["counts"])).decode(), end="")


if __name__ == "__main__":
    main()
