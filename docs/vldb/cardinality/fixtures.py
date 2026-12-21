"""Exercise numeric scans and suffix counts against explicit SPARQL bag extensions."""
import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random

from . import java
from audit_pack import require
from prepare import digest

A, B, C, D, E, X = [f"<urn:test:{k}>" for k in "abcdex"]
P, Q, R, MISS = [f"<urn:test:{k}>" for k in "pqru"]
TYPED = '"01"^^<http://www.w3.org/2001/XMLSchema#integer>'
XSD = '"1"^^<http://www.w3.org/2001/XMLSchema#integer>'
GRAPH = [
    (A, P, A), (A, P, B), (A, P, C), (A, P, D),
    (B, P, C), (C, P, D), (C, P, X), (B, Q, A),
    (B, Q, D), (B, Q, '"b"@en'), (C, Q, A),
    (A, R, TYPED), (A, R, XSD), (A, R, '"a"@en'), (A, R, '"a"@fr'),
    (C, R, "_:blank"), ("_:blank", Q, B), ("_:blank", P, D),
    (E, P, X), (E, Q, D), (E, R, '"tail"'),
]


def extend(graph, pattern, current):
    """Enumerate every compatible extension directly, with no factored counts."""
    if not pattern:
        yield current
        return
    for triple in graph:
        row = current.copy()
        for key, term in zip(pattern[0], triple, strict=True):
            if key.startswith("?"):
                if row.setdefault(key, term) != term:
                    break
            elif key != term:
                break
        else:
            yield from extend(graph, pattern[1:], row)


def solve(graph, mandatory, arms):
    left = list(extend(graph, mandatory, {}))
    for arm in arms:
        result = []
        for binding in left:
            result.extend(list(extend(graph, arm, binding)) or [binding])
        left = result
    return len(left)


def query(mandatory, arms):
    def block(atoms):
        return " . ".join(" ".join(t) for t in atoms)

    suffix = "".join(" OPTIONAL { " + block(arm) + " }" for arm in arms)
    return ("SELECT * WHERE { " + block(mandatory) + suffix + " }").encode()


def examples():
    s, x, y, z, p = "?s", "?x", "?y", "?z", "?p"
    for term in ((s, P, x), (s, Q, B), (A, R, y), (A, p, x), (A, p, B), (s, p, X), (s, p, x),
                 (s, P, s), (s, MISS, x), (X, P, x), (s, R, E), (s, Q, x)):
        yield [term], []
    for mandatory, arms in (
        ([(s, P, x), (s, P, x)], []),
        ([(s, P, x), (s, P, y)], [[(s, Q, z)]]),
        ([(s, P, x)], [[(s, R, y), (s, Q, z)]]),
        ([(s, P, x)], [[(s, R, y)], [(s, Q, z)]]),
        ([(s, P, x)], [[(x, Q, y)], [(y, R, z)]]),
        ([(s, P, x)], [[(x, MISS, y)], [(y, Q, z)]]),
        ([(s, P, x)], [[(s, R, y), (y, Q, z)]]),
        ([(s, P, x), (x, P, y), (y, Q, s)], []),
        ([(s, P, x), (z, P, y)], [[(s, Q, y)]]),
        ([(s, P, x), (s, Q, x)], []),
        ([(s, P, x), (x, Q, y), (y, R, z)], []),
        ([(s, P, x), (y, P, x), (s, Q, z), (y, Q, z)], []),
        ([(s, P, x)], [[(s, P, s)], [(s, MISS, z)]]),
        ([(s, P, x), (y, P, z)], []),
    ):
        yield mandatory, arms
    rng = Random(595)

    def atom():
        return rng.choice([s, x, y, z, A, E]), rng.choice([P, Q, R, MISS]), rng.choice([s, x, y, z, B, D, X])

    for _ in range(320):
        yield [atom() for _ in range(rng.randint(1, 4))], [
            [atom() for _ in range(rng.randint(1, 2))] for _ in range(rng.randrange(3))]
    for _ in range(64):
        degree = rng.randrange(1, 4)
        mandatory = [(s, rng.choice([P, Q, R]), f"?m{i}") for i in range(degree)]
        yield mandatory, [[(s, rng.choice([P, Q, R]), f"?o{i}")] for i in range(rng.randrange(3))]


def check(records, oracle):
    status = Counter()
    for i, (entry, n) in enumerate(zip(records, oracle, strict=True)):
        status[entry["status"]] += 1
        if entry["status"] in ("count", "stars"):
            require(entry["rows"] == n, f"fixture count discrepancy at index {i}")
        else:
            require(entry["rows"] is None, "rejection published partial count")
    return status


def run(tool, folder):
    java_cmd = java.compile_java(tool, folder)
    dataset = folder / "fixture.nt"
    dataset.write_text("".join(" ".join(t) + " .\n" for t in GRAPH))
    hdt = folder / "fixture.hdt"
    java.execute(folder, "tiny", [*java_cmd, "TinyHdt", dataset, hdt])
    suite = list(examples())
    answers = [solve(GRAPH, *case) for case in suite]
    texts = [query(*case) for case in suite]
    # 32 distinct leaves, each with four choices. The scan must
    # widen exactly while the checked long interpreter must refuse.
    texts.append(query([(A, P, f"?t{i}") for i in range(32)], []))
    answers.append(4**32)
    data = b"".join(line + b"\n" for line in texts)
    result = dict(graph_sha256=digest(dataset.read_bytes()), input_sha256=digest(data),
                  counts_sha256=digest(json.dumps(answers).encode()), cases=len(texts))
    for mode, label in (("scan", "fixture"), ("join", "joins")):
        body = java.execute(folder, mode, [*java_cmd, "HdtSizes", hdt, str(len(GRAPH)), label], data)
        header, records = java.unpack(body, len(texts), mode)
        stats = check(records, answers)
        if mode == "scan":
            require(records[-1]["rows"] == 4**32 and header["triples"] == len(GRAPH), "scan overflow")
            require(set(stats) <= {"stars", "arm_join", "leaf_join", "predicate_join"}, "fixture scan rejection")
        else:
            require(records[-1]["status"] == "overflow" and stats["overflow"] == 1, "unexpected overflow")
            require(set(stats) <= {"count", "predicate_join", "overflow"}, "fixture join rejection")
        result[mode] = dict(statuses=stats, answers_sha256=digest(body))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path)
    parser.add_argument("private", type=Path)
    args = parser.parse_args()
    args.private.mkdir()
    print(json.dumps(run(args.tool, args.private), sort_keys=True, indent=2))
